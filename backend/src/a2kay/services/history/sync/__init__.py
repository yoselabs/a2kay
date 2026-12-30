from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import git_porcelain as git
from atomic_io import atomic_write_text

from a2kay.core.vault.merge_switch import record_merge_on
from a2kay.core.writes.read_only import SYNC_PRINCIPAL, read_only
from a2kay.core.writes.write_scope import WriteScope
from a2kay.services.history import maintenance, own_files
from a2kay.services.history.commits import (
    COMMITTER,
    EXTERNAL_EDIT,
    SERVER_COMMIT_CONFIG,
    NullHistory,
    edited_by_hand,
)
from a2kay.services.history.sync import adapter, legacy, support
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
    sync_stopped,
)
from a2kay.services.history.sync.support import FormatRefusedError, Memory, split_upstream, sync_identity
from a2kay.services.history.write_lock import git_write_lock, remote_lock

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.services.history.commits import History, HistoryHealth
    from a2kay.wire.models import HistorySyncResult

log = logging.getLogger(__name__)

_TRANSFER_CONFIG = {**SERVER_COMMIT_CONFIG, **support.STALLED_TRANSFER}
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
    return HistorySync(
        layout.vault_root,
        instance=layout.instance,
        status_path=layout.history_status_path,
        mode=support.remote_mode(),
        scope=scope,
        history=history,
        reindex=reindex,
        after_merge=after_merge,
        clock=clock,
        health=history.health,
    )


class HistorySync:
    def __init__(
        self,
        vault: Path,
        *,
        instance: str,
        status_path: Path,
        mode: support.RemoteMode | str = "auto",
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
        self.mode: support.RemoteMode = "off" if mode == "off" else "auto"
        self.clock = clock
        self.classify: Callable[[str], git.RemoteFailure] = git.classify_remote_failure
        self.lock = MergeLock(vault, status_path)
        self._scope = scope or WriteScope()
        self._history: History = history or NullHistory()
        self._reindex = reindex
        self._after_merge = after_merge
        self._health = health
        self._m = Memory(status=read_status(status_path))

    @property
    def needs_sync(self) -> bool:
        return self._m.needs_sync

    def wants_push(self) -> bool:
        if self.mode == "off" or self._m.auth_blocked or self._m.needs_sync or not self._ready() or self.lock.locked():
            return False
        if self._m.next_attempt is not None and self.clock() < self._m.next_attempt:
            return False
        return self._ahead() > 0

    def mark_pending(self) -> HistoryStatus:
        return self._set("pending", unpushed=self._ahead())

    async def sync(self, *, finish: bool = True, fetch_timeout: float = support.TRANSFER_TIMEOUT) -> HistorySyncResult:
        try:
            return await self._sync(finish=finish, fetch_timeout=fetch_timeout)
        finally:
            await asyncio.to_thread(self._maintain)

    async def _sync(self, *, finish: bool, fetch_timeout: float) -> HistorySyncResult:
        if not record_merge_on():
            self.lock.clear_record_lock()
        if (early := self._early(locked_too=False)) is not None:
            return self._done(early)
        if self.lock.locked() and not finish and not record_merge_on():
            return self._done(self._set("conflict"))
        lfs = False
        if not self.lock.locked() or (self.lock.record_lock() and not git.merge_in_progress(self.vault)):
            try:
                lfs = await asyncio.to_thread(self._fetch, fetch_timeout)
            except (git.RemoteError, FormatRefusedError) as exc:
                return self._done(self._set("format", last_error=str(exc)) if isinstance(exc, FormatRefusedError) else self._failed(exc))
        async with self._scope(label="sync", principal=SYNC_PRINCIPAL):
            if self.lock.locked():
                outcome = await asyncio.to_thread(self._finish)
            else:
                if not read_only():
                    await asyncio.to_thread(self._history.record_dirty, EXTERNAL_EDIT, principal="fs", select=edited_by_hand)
                outcome = await asyncio.to_thread(self._merge_locally, lfs=lfs)
        if outcome.state == "conflict":
            return self._done(self._set("conflict", conflicted=outcome.conflicted, last_error=outcome.error, merge="conflict"))
        if outcome.state == "blocked":
            return self._done(self._set("blocked", last_error=outcome.error, merge="blocked"))
        self._m.needs_sync = False
        await self._after(outcome)
        return self._done(self._set(self._m.status.state, merge=outcome.state, conflicted=()))

    async def _after(self, outcome: git.MergeResult) -> None:
        if outcome.changed and self._reindex is not None:
            await self._reindex()
        if read_only():
            return
        if (outcome.changed or record_merge_on()) and self._after_merge is not None:
            try:
                await self._after_merge()
            except Exception:
                log.exception("post-merge check failed; inspect the vault locally", exc_info=RuntimeError("details withheld"))
                if record_merge_on():
                    raise
        await asyncio.to_thread(self._push_now)

    def push_now(self) -> HistoryStatus:
        status = self._push_now()
        self._maintain()
        return status

    def _maintain(self) -> None:
        if self.mode == "off" or read_only() or not self._history.health().tracked:
            return
        maintenance.pack_loose(self.vault, merge_locked=self.lock.locked)

    def _push_now(self) -> HistoryStatus:
        if (early := self._early()) is not None:
            return early
        self._m.auth_blocked = False
        ahead = self._ahead()
        if ahead == 0:
            return self._set("ok", unpushed=0)
        try:
            with remote_lock(self.vault):
                if self._history.lfs_ready():
                    remote, _branch = split_upstream(git.upstream(self.vault, ambient=os.environ))
                    git.lfs_push(self.vault, remote, "HEAD", config=SERVER_COMMIT_CONFIG, ambient=os.environ)
                git.push(self.vault, config=_TRANSFER_CONFIG, ambient=os.environ, timeout=support.TRANSFER_TIMEOUT)
        except git.RemoteError as exc:
            return self._failed(exc)
        self._m.offline_since = None
        self._m.failures = 0
        self._m.next_attempt = None
        return self._set("ok", unpushed=0)

    def _fetch(self, fetch_timeout: float) -> bool:
        with remote_lock(self.vault):
            upstream = git.upstream(self.vault, ambient=os.environ)
            remote, _branch = split_upstream(upstream)
            git.fetch(self.vault, remote, timeout=fetch_timeout, config=_TRANSFER_CONFIG, ambient=os.environ)
            lfs = upstream is not None and self._history.lfs_ready()
            if (problem := support.upstream_format_problem(self.vault)) is not None:
                raise FormatRefusedError(problem)
            if lfs:
                git.lfs_fetch(self.vault, remote, upstream, timeout=fetch_timeout, config=SERVER_COMMIT_CONFIG, ambient=os.environ)
            return lfs

    def _merge_locally(self, *, lfs: bool) -> git.MergeResult:
        with remote_lock(self.vault), git_write_lock(self.vault):
            outcome = self._merge()
            if lfs and outcome.state not in ("conflict", "blocked"):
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
        if record_merge_on() and not (
            git.is_ancestor(self.vault, upstream, "HEAD", ambient=os.environ)
            or git.is_ancestor(self.vault, "HEAD", upstream, ambient=os.environ)
        ):
            return adapter.merge(self.vault, upstream)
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
        if self.lock.recovering() and (recovered := legacy.resume(self.vault)) is not None:
            return recovered
        if record_merge_on() and (git.merge_in_progress(self.vault) or self.lock.recovering()):
            return legacy.finish(self.vault)
        if self.lock.record_lock() and not git.merge_in_progress(self.vault):
            outcome = self._merge()
            if outcome.state not in {"conflict", "blocked"}:
                self.lock.clear_record_lock()
            return outcome
        if (held := own_files.unfinished_merge(self.vault)) is not None:
            return held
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
        if (problem := support.local_format_problem(self.vault)) is not None:
            return self._set("format", last_error=problem)
        return None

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
            self._m.needs_sync = True
            return self._set("pending", unpushed=self._ahead())
        state: HistoryState = "offline" if support.unreachable(reason, str(exc)) else "failed"
        self._m.offline_since = self._m.offline_since or now
        self._m.failures += 1
        factor: int = 2 ** min(self._m.failures, 10)
        wait = min(PUSH_DELAY * factor, _BACKOFF_MAX)
        self._m.next_attempt = now + wait
        log.warning("history sync: %s (%s); %s commit(s) waiting, next attempt in %s", state, type(exc).__name__, self._ahead(), wait)
        return self._set(state, last_error=str(exc), unpushed=self._ahead())

    def _alerts(self, state: HistoryState, health: HistoryHealth | None, last_error: str | None) -> tuple[str, ...]:
        alerts: list[str] = []
        if state in {"auth", "conflict", "blocked", "failed"}:
            alerts.append(state)
        if state == "format":
            alerts.append(FORMAT_ALERT + (last_error or "the vault's format is not the one this a2kay reads"))
        since = self._m.offline_since if state in {"offline", "failed"} else None
        if since is not None and self.clock() - since > OFFLINE_ALERT_AFTER:
            alerts.append(f"{state}>24h")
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
            last_error=(
                last_error
                if state in {"offline", "failed", "auth", "blocked", "format"} or (state == "conflict" and record_merge_on())
                else None
            ),
            degraded=bool(health and health.degraded),
            refused=health.refused if health else (),
            checked_at=self.clock().isoformat(),
            synced_at=previous.synced_at,
        )
        self._write(status)
        return status

    def _write(self, status: HistoryStatus) -> None:
        status = replace(status, stopped_since=(self._m.status.stopped_since or status.checked_at) if sync_stopped(status) else None)
        if status == self._m.status and self.status_path.exists():
            return
        self._m.status = status
        try:
            self.status_path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.status_path, status.to_json())
        except OSError:
            log.exception("history: could not write the status snapshot", exc_info=RuntimeError("details withheld"))


def make_history_sync_service(
    sync: HistorySync,
    *,
    tick: float = 5.0,
    commit_time: Callable[[], datetime | None] | None = None,
) -> Callable[[object], Coroutine[object, object, None]]:
    last_commit = commit_time or (lambda: support.head_commit_time(sync.vault))

    async def service(_ctx: object) -> None:
        try:
            await sync.sync(finish=False, fetch_timeout=_START_TIMEOUT)
        except Exception:
            log.exception("first sync failed; inspect local history", exc_info=RuntimeError("details withheld"))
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
                log.exception("sync tick failed; inspect local history", exc_info=RuntimeError("details withheld"))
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
    "history_report",
    "history_sync_for",
    "make_history_sync_service",
    "pending_paths",
    "read_status",
    "read_status_for_surface",
    "record_format_refusal",
    "stop_line",
    "sync_result",
]
