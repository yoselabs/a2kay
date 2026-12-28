"""The server syncs the vault with its remote (server-owned-history D11, D12, D16, D18, D32-D36).

What leaves the machine: a push of the current branch about 30 seconds after the last
commit, one at a time. What arrives: at start, about every 10 minutes, after a push the
remote rejected, and whenever the owner asks (`a2kay sync`, the menu bar's "Sync now"), a
sync fetches, commits any hand edit still waiting for the watcher, merges the remote branch
(a fast-forward, or a merge commit by principal ``sync``), re-indexes what the merge
changed and pushes. It holds the write scope while it commits and merges, so no verb writes
mid-merge. It never rebases and never forces.

Failures are named, never swallowed:

- ``offline`` — the network. Retried with backoff; alerts only once commits have waited
  more than 24 hours.
- ``auth`` — credentials refused. Not retried (it would fail the same way); alerts at once.
- ``blocked`` — a local file the merge would overwrite. Nothing changes; alerts.
- ``format`` — the vault's recorded format (ADR 0051) is not the one this a2kay reads: a pull that
  would bring a newer format in is stopped before anything is written, and a vault already in a
  newer one is not synced. Nothing changes; alerts with what to do (update a2kay, or ``a2kay migrate``).
- ``conflict`` — the merge conflicted. It is left in progress with markers in the files and
  the whole knowledge base is locked (:class:`MergeLock`): every verb refuses, history
  commits nothing, nothing is pushed. A person resolves the files in the vault folder — by
  hand or with an AI that has file access — and runs `a2kay sync`, which finishes the merge
  once no marker is left. A periodic sync never finishes it on its own.

The state is written to a small JSON file in the instance's derived root (never the
vault), because the processes that report it — ``admin health``, ``admin history_status``,
``a2kay status``, the menu bar — are not the serve process that holds it. The same root
holds the sync request file through which `a2kay sync` reaches a running server.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Literal

import git_porcelain as git
from atomic_io import atomic_write_text

from a2kay.core.vault.vault_format import FORMAT_FILE, VAULT_FORMAT, format_problem, parse_format, read_format
from a2kay.core.writes.read_only import SYNC_PRINCIPAL, read_only
from a2kay.core.writes.write_scope import WriteScope
from a2kay.services.history.commits import (
    COMMITTER,
    EXTERNAL_EDIT,
    SERVER_COMMIT_CONFIG,
    NullHistory,
    edited_by_hand,
)
from a2kay.services.history.sync.lock import LOCK_EXEMPT, LOCK_HINT, MergeLock
from a2kay.services.history.sync.report import history_report, pending_paths, sync_result
from a2kay.services.history.sync.status import (
    ALERT_TEXT,
    FORMAT_ALERT,
    HistoryState,
    HistoryStatus,
    alert_text,
    read_status,
    read_status_for_surface,
    record_format_refusal,
    stop_line,
)
from a2kay.services.history.sync.support import FormatRefusedError, Memory, remote_lock, split_upstream, sync_identity
from a2kay.services.history.write_lock import git_write_lock

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.services.history.commits import History, HistoryHealth
    from a2kay.wire.models import HistorySyncResult

log = logging.getLogger(__name__)

RemoteMode = Literal["auto", "off"]


PUSH_DELAY = timedelta(seconds=30)
FETCH_EVERY = timedelta(minutes=10)
OFFLINE_ALERT_AFTER = timedelta(hours=24)
_BACKOFF_MAX = timedelta(minutes=15)
_START_TIMEOUT = 15.0


def history_sync_for(
    layout: VaultLayout,
    *,
    scope: WriteScope,
    history: History,
    reindex: Callable[[], Awaitable[object]] | None = None,
    after_merge: Callable[[], Awaitable[object]] | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> HistorySync:
    """The sync for a vault layout, honouring ``A2KAY_HISTORY_REMOTE``."""
    return HistorySync(
        layout.vault_root,
        instance=layout.instance,
        status_path=layout.history_status_path,
        mode=remote_mode(),
        scope=scope,
        history=history,
        reindex=reindex,
        after_merge=after_merge,
        clock=clock,
        health=history.health,
    )


def remote_mode(environ: dict[str, str] | None = None) -> RemoteMode:
    """``A2KAY_HISTORY_REMOTE``: ``auto`` (default) syncs when there is an upstream; ``off``
    keeps history local and contacts no remote (D15)."""

    value = (environ if environ is not None else dict(os.environ)).get("A2KAY_HISTORY_REMOTE", "auto").strip().lower()
    return "off" if value == "off" else "auto"


class HistorySync:
    """Keeps one vault's history in step with its upstream."""

    def __init__(
        self,
        vault: Path,
        *,
        instance: str,
        status_path: Path,
        mode: RemoteMode | str = "auto",
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        scope: WriteScope | None = None,
        history: History | None = None,
        reindex: Callable[[], Awaitable[object]] | None = None,
        after_merge: Callable[[], Awaitable[object]] | None = None,
        health: Callable[[], HistoryHealth] | None = None,
    ) -> None:
        self.vault = vault
        self.instance = instance
        self.status_path = status_path
        self.mode: RemoteMode = "off" if mode == "off" else "auto"
        self.clock = clock
        self.classify: Callable[[str], git.RemoteFailure] = git.classify_remote_failure
        self.lock = MergeLock(vault, status_path)
        self._scope = scope or WriteScope()
        self._history: History = history or NullHistory()
        self._reindex = reindex
        self._after_merge = after_merge
        self._health = health
        # The last status survives a restart, so a merge left conflicted still knows its files.
        self._m = Memory(status=read_status(status_path))

    @property
    def needs_sync(self) -> bool:
        """True when a push was rejected because the remote moved: the next tick syncs."""
        return self._m.needs_sync

    # --- what the service asks ---------------------------------------------------

    def wants_push(self) -> bool:
        """True when there are commits to push and nothing a retry cannot fix is in the way."""
        if self.mode == "off" or self._m.auth_blocked or self._m.needs_sync or not self._ready() or self.lock.locked():
            return False
        if self._m.next_attempt is not None and self.clock() < self._m.next_attempt:
            return False
        return self._ahead() > 0

    def mark_pending(self) -> HistoryStatus:
        return self._set("pending", unpushed=self._ahead())

    # --- operations ---------------------------------------------------------------

    async def sync(self, *, finish: bool = True, fetch_timeout: float = 120) -> HistorySyncResult:
        """Fetch, merge what the remote has, re-index it and push (D11).

        While the knowledge base is locked, ``finish`` (an owner's explicit sync) completes
        the merge once no conflicted file holds a marker; without it (the periodic sync)
        nothing changes.
        """
        if (early := self._early(locked_too=False)) is not None:
            return self._done(early)
        if self.lock.locked() and not finish:
            return self._done(self._set("conflict"))
        lfs = False
        if not self.lock.locked():
            # The network runs outside the write scope (unblock-the-loop D2): a fetch can
            # take minutes, and every verb would wait on it. It writes only under `.git`.
            try:
                lfs = await asyncio.to_thread(self._fetch, fetch_timeout)
            except (git.RemoteError, FormatRefusedError) as exc:
                return self._done(self._set("format", last_error=str(exc)) if isinstance(exc, FormatRefusedError) else self._failed(exc))
        async with self._scope(label="sync", principal=SYNC_PRINCIPAL):
            if self.lock.locked():
                outcome = await asyncio.to_thread(self._finish)
            else:
                # A hand edit the watcher has not batched yet would otherwise be overwritten
                # or merged unrecorded (D33).
                if not read_only():
                    await asyncio.to_thread(self._history.record_dirty, EXTERNAL_EDIT, principal="fs", select=edited_by_hand)
                outcome = await asyncio.to_thread(self._merge_locally, lfs=lfs)
        if outcome.state == "conflict":
            return self._done(self._set("conflict", conflicted=outcome.conflicted, merge="conflict"))
        if outcome.state == "blocked":
            return self._done(self._set("blocked", last_error=outcome.error, merge="blocked"))
        self._m.needs_sync = False
        await self._after(outcome)
        return self._done(self._set(self._m.status.state, merge=outcome.state, conflicted=()))

    async def _after(self, outcome: git.MergeResult) -> None:
        """Re-index what the merge brought, check it for duplicates, push. A read-only server stops after the re-index:
        it fast-forwarded, and never pushes."""
        if outcome.changed and self._reindex is not None:
            await self._reindex()
        if read_only():
            return
        if outcome.changed and self._after_merge is not None:
            # Before the push, so a duplicate the merge made never reaches the remote (ADR 0090). A failure here is the
            # check's, never the sync's: the merge stands and the push goes on.
            try:
                await self._after_merge()
            except Exception:
                log.exception("the check after a merge failed")
        await asyncio.to_thread(self.push_now)

    def push_now(self) -> HistoryStatus:
        """One push attempt now. Clears an ``auth`` block: the operator may have fixed it."""
        if (early := self._early()) is not None:
            return early
        self._m.auth_blocked = False
        ahead = self._ahead()
        if ahead == 0:
            return self._set("ok", unpushed=0)
        try:
            with remote_lock(self.vault):
                if self._history.lfs_ready():
                    # No LFS hook is installed: the objects go up here, before the ref (D6).
                    remote, _branch = split_upstream(git.upstream(self.vault, ambient=os.environ))
                    git.lfs_push(self.vault, remote, "HEAD", config=SERVER_COMMIT_CONFIG, ambient=os.environ)
                git.push(self.vault, config=SERVER_COMMIT_CONFIG, ambient=os.environ)
        except git.RemoteError as exc:
            return self._failed(exc)
        self._m.offline_since = None
        self._m.failures = 0
        self._m.next_attempt = None
        return self._set("ok", unpushed=0)

    # --- internals ----------------------------------------------------------------

    def _fetch(self, fetch_timeout: float) -> bool:
        """Fetch, then download the LFS objects the remote branch needs; True when LFS is in use.

        The LFS download comes before the merge so git's checkout never downloads: a
        download failing inside a checkout makes git restore the tree, and that restore can
        fail too, leaving a dirty tree the conflict lock cannot see (D6). A failed download
        raises ``RemoteError`` like a failed fetch, and nothing is merged.
        """
        with remote_lock(self.vault):
            upstream = git.upstream(self.vault, ambient=os.environ)
            remote, _branch = split_upstream(upstream)
            git.fetch(self.vault, remote, timeout=fetch_timeout, config=SERVER_COMMIT_CONFIG, ambient=os.environ)
            lfs = upstream is not None and self._history.lfs_ready()
            # Before anything is merged: a pull that brings a newer format in is stopped here (ADR 0051).
            if (problem := self._upstream_format_problem()) is not None:
                raise FormatRefusedError(problem)
            if lfs:
                git.lfs_fetch(self.vault, remote, upstream, timeout=fetch_timeout, config=SERVER_COMMIT_CONFIG, ambient=os.environ)
            return lfs

    def _merge_locally(self, *, lfs: bool) -> git.MergeResult:
        """Merge what was fetched and fill LFS pointers: local only, under the write scope.

        Lock order is scope, then remote lock, then the git write lock; a push takes only the
        remote lock and a verb's commit the scope, then the git write lock, so there is no cycle. A verb that committed during the fetch is
        merged with like any other local commit.
        """
        with remote_lock(self.vault), git_write_lock(self.vault):
            outcome = self._merge()
            if lfs and outcome.state not in ("conflict", "blocked"):
                # A clone made before LFS was configured holds pointer files; fill them.
                git.lfs_checkout(self.vault, ambient=os.environ)
            return outcome

    def _merge(self) -> git.MergeResult:
        upstream = git.upstream(self.vault, ambient=os.environ)
        if upstream is None:
            return git.MergeResult("up_to_date")
        if read_only() and not (
            git.is_ancestor(self.vault, upstream, "HEAD", ambient=os.environ)
            or git.is_ancestor(self.vault, "HEAD", upstream, ambient=os.environ)
        ):
            msg = f"read-only: {upstream} and this vault have each moved on; a read-only server never merges"
            return git.MergeResult("blocked", error=msg)
        return git.merge(
            self.vault,
            upstream,
            author=sync_identity(),
            committer=COMMITTER,
            message=f"sync: merge {upstream}",
            trailers=[("A2kay-Principal", SYNC_PRINCIPAL)],
            config=SERVER_COMMIT_CONFIG,
            ambient=os.environ,
        )

    def _finish(self) -> git.MergeResult:
        with git_write_lock(self.vault):
            return self._finish_held()

    def _finish_held(self) -> git.MergeResult:
        return git.finish_merge(
            self.vault,
            self.lock.conflicted(),
            author=sync_identity(),
            committer=COMMITTER,
            message="sync: merge resolved by hand",
            trailers=[("A2kay-Principal", SYNC_PRINCIPAL)],
            config=SERVER_COMMIT_CONFIG,
            ambient=os.environ,
        )

    def _ready(self) -> bool:
        return git.is_repo(self.vault) and git.upstream(self.vault, ambient=os.environ) is not None

    def _early(self, *, locked_too: bool = True) -> HistoryStatus | None:
        if self.mode == "off":
            return self._set("off")
        if not git.is_repo(self.vault):
            return self._set("untracked")
        if locked_too and self.lock.locked():
            return self._set("conflict")
        if git.upstream(self.vault, ambient=os.environ) is None:
            return self._set("no_remote", unpushed=0)
        if (problem := self._local_format_problem()) is not None:
            return self._set("format", last_error=problem)
        return None

    def _local_format_problem(self) -> str | None:
        """Why the vault itself is in a newer format than this a2kay reads, else ``None``.

        Only a newer record stops history: an older or missing one is the serve start's refusal (it never runs on it),
        and a bare repository without a record is not a vault this check can speak for.
        """
        recorded = read_format(self.vault)
        return format_problem(recorded) if recorded is not None and recorded > VAULT_FORMAT else None

    def _upstream_format_problem(self) -> str | None:
        """Why merging the fetched upstream would bring in a newer format than this a2kay reads, else ``None``."""
        upstream = git.upstream(self.vault, ambient=os.environ)
        if upstream is None:
            return None
        text = git.try_git(self.vault, "show", f"{upstream}:.a2kay/{FORMAT_FILE}", ambient=os.environ)
        recorded = parse_format(text)
        return format_problem(recorded) if recorded is not None and recorded > VAULT_FORMAT else None

    def _ahead(self) -> int:
        out = git.try_git(self.vault, "rev-list", "--count", "@{upstream}..HEAD", ambient=os.environ).strip()
        return int(out) if out.isdigit() else 0

    def _failed(self, exc: git.RemoteError) -> HistoryStatus:
        reason = self.classify(str(exc))
        now = self.clock()
        if reason == "auth":
            self._m.auth_blocked = True
            return self._set("auth", last_error=str(exc), unpushed=self._ahead())
        if reason == "rejected":
            # The remote moved on: the next tick syncs, which merges and pushes again.
            self._m.needs_sync = True
            return self._set("pending", unpushed=self._ahead())
        # offline, or anything git would answer differently next time: back off and retry.
        self._m.offline_since = self._m.offline_since or now
        self._m.failures += 1
        factor: int = 2 ** min(self._m.failures, 10)
        wait = min(PUSH_DELAY * factor, _BACKOFF_MAX)
        self._m.next_attempt = now + wait
        log.warning("history sync: offline (%s); %s commit(s) waiting, next attempt in %s", exc, self._ahead(), wait)
        return self._set("offline", last_error=str(exc), unpushed=self._ahead())

    def _alerts(self, state: HistoryState, health: HistoryHealth | None, last_error: str | None) -> tuple[str, ...]:
        alerts: list[str] = []
        if state in ("auth", "conflict", "blocked"):
            alerts.append(state)
        if state == "format":
            alerts.append(FORMAT_ALERT + (last_error or "the vault's format is not the one this a2kay reads"))
        if state == "offline" and self._m.offline_since is not None and self.clock() - self._m.offline_since > OFFLINE_ALERT_AFTER:
            alerts.append("offline>24h")
        if health is not None and health.degraded:
            alerts.append("degraded")
        if health is not None and health.refused:
            alerts.append("refused")
        if health is not None and health.lfs_missing:
            alerts.append("lfs_missing")
        if health is not None and health.attributes_stale:
            alerts.append("attributes_stale")
        return tuple(alerts)

    def _done(self, status: HistoryStatus) -> HistorySyncResult:
        """Stamp the end of one sync, so a waiting `a2kay sync` knows its request was served.
        Wall-clock time, never the injected clock: another process compares it with its own."""
        stamped = replace(status, synced_at=datetime.now(UTC).isoformat())
        self._write(stamped)
        return sync_result(stamped)

    def _set(
        self,
        state: HistoryState,
        *,
        unpushed: int | None = None,
        last_error: str | None = None,
        conflicted: tuple[str, ...] | None = None,
        merge: str | None = None,
    ) -> HistoryStatus:
        health = self._health() if self._health is not None else None
        if health is not None and health.degraded and state in ("ok", "pending"):
            state = "degraded"
        if state == "ok":
            self._m.offline_since = None
        previous = self._m.status
        status = HistoryStatus(
            state=state,
            alerts=self._alerts(state, health, last_error),
            unpushed=previous.unpushed if unpushed is None else unpushed,
            unpushed_since=self._m.offline_since.isoformat() if self._m.offline_since else None,
            conflicted=(previous.conflicted if conflicted is None else conflicted) if state == "conflict" else (),
            merge=merge if merge is not None else previous.merge,
            last_error=last_error if state in ("offline", "auth", "blocked", "format") else None,
            degraded=bool(health and health.degraded),
            refused=health.refused if health else (),
            checked_at=self.clock().isoformat(),
            synced_at=previous.synced_at,
        )
        self._write(status)
        return status

    def _write(self, status: HistoryStatus) -> None:
        if status == self._m.status and self.status_path.exists():
            return
        self._m.status = status
        try:
            self.status_path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.status_path, status.to_json())
        except OSError:
            log.exception("history: could not write %s", self.status_path)


def head_commit_time(vault: Path) -> datetime | None:
    """When ``HEAD`` was committed, or None on an empty or missing repository."""
    out = git.try_git(vault, "log", "-1", "--format=%cI", ambient=os.environ).strip()
    return datetime.fromisoformat(out) if out else None


def make_history_sync_service(
    sync: HistorySync,
    *,
    tick: float = 5.0,
    commit_time: Callable[[], datetime | None] | None = None,
) -> Callable[[object], Coroutine[object, object, None]]:
    """Build the sync service as one of serve's services: ``async def service(ctx)``."""
    last_commit = commit_time or (lambda: head_commit_time(sync.vault))

    async def service(_ctx: object) -> None:
        try:
            await sync.sync(finish=False, fetch_timeout=_START_TIMEOUT)
        except Exception:
            log.exception("history sync service: the first sync failed")
        last_sync = sync.clock()
        while True:
            try:
                now = sync.clock()
                if sync.needs_sync or now - last_sync >= FETCH_EVERY:
                    await sync.sync(finish=False)
                    last_sync = now
                elif await asyncio.to_thread(sync.wants_push):
                    committed = await asyncio.to_thread(last_commit)
                    if committed is None or now - committed >= PUSH_DELAY:
                        await asyncio.to_thread(sync.push_now)
                    else:
                        await asyncio.to_thread(sync.mark_pending)
            except Exception:
                # The service outlives any one failure; the next tick tries again.
                log.exception("history sync service: tick failed")
            await asyncio.sleep(tick)

    return service


__all__ = [
    "ALERT_TEXT",
    "FETCH_EVERY",
    "LOCK_EXEMPT",
    "LOCK_HINT",
    "PUSH_DELAY",
    "HistoryState",
    "HistoryStatus",
    "HistorySync",
    "MergeLock",
    "alert_text",
    "head_commit_time",
    "history_report",
    "history_sync_for",
    "make_history_sync_service",
    "pending_paths",
    "read_status",
    "read_status_for_surface",
    "record_format_refusal",
    "remote_mode",
    "stop_line",
    "sync_result",
]
