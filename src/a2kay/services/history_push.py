"""The remote is push-only (server-owned-history D11, D16, D18).

The server owns the working tree, so nothing from the remote is ever merged, pulled or
rebased into it while it runs. What leaves the machine: a push of the current branch
about 30 seconds after the last commit, one at a time, and a fetch every ~10 minutes that
only updates the remote-tracking refs to notice divergence.

Failures are named, never swallowed:

- ``offline`` — the network. Retried with backoff; alerts only once commits have waited
  more than 24 hours.
- ``auth`` — credentials refused. Not retried (it would fail the same way); alerts at once.
- ``diverged`` — the remote's branch is not an ancestor of ``HEAD`` (someone else pushed,
  or this is a clone that is behind). The branch is never forced: ``HEAD`` is parked on
  ``a2kay/diverged/<instance>/<YYYYMMDD-HHMM>`` so both sides stay whole, and the operator
  resolves it with ``a2kay admin history resolve``.

The state is written to a small JSON file in the instance's derived root (never the
vault), because the processes that report it — ``admin health``, ``admin history status``,
the menu bar — are not the serve process that holds it.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import git_porcelain as git
from atomic_io import atomic_write_text

from a2kay.services.history import COMMITTER, SWEEP_CAP_BYTES, refused
from a2kay.wire.models import HistoryReport, HistoryResolveResult, PendingPaths

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine

    from a2kay.core.layout import VaultLayout
    from a2kay.services.history import HistoryHealth

log = logging.getLogger(__name__)

HistoryState = Literal["ok", "pending", "offline", "auth", "diverged", "degraded", "no_remote", "off", "untracked", "unknown"]
RemoteMode = Literal["auto", "off"]

PUSH_DELAY = timedelta(seconds=30)
FETCH_EVERY = timedelta(minutes=10)
OFFLINE_ALERT_AFTER = timedelta(hours=24)
_BACKOFF_MAX = timedelta(minutes=15)
_START_TIMEOUT = 15.0


@dataclass(frozen=True)
class HistoryStatus:
    """One snapshot of history's health, as the operator surfaces show it."""

    state: HistoryState = "unknown"
    alerts: tuple[str, ...] = ()
    unpushed: int = 0
    unpushed_since: str | None = None
    diverged_ref: str | None = None
    last_error: str | None = None
    degraded: bool = False
    refused: tuple[str, ...] = ()
    checked_at: str | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    @classmethod
    def from_json(cls, text: str) -> HistoryStatus:
        raw: dict[str, Any] = json.loads(text)
        raw["alerts"] = tuple(raw.get("alerts") or ())
        raw["refused"] = tuple(raw.get("refused") or ())
        known = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in raw.items() if k in known})


def read_status(path: Path) -> HistoryStatus:
    """The last status the serve process wrote, or ``unknown`` when there is none."""
    try:
        return HistoryStatus.from_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return HistoryStatus()


# Each alert in plain words, with what to do (D18). Shared by every operator surface.
ALERT_TEXT = {
    "diverged": "History: the remote has commits this vault lacks — run `a2kay admin history_resolve`",
    "auth": "History: the remote refused the push — check its credentials",
    "offline>24h": "History: not pushed for over a day — the remote is unreachable",
    "degraded": "History: commits are failing — see the logs",
    "refused": "History: files that look like secrets were kept out of history",
}


def alert_text(alert: str) -> str:
    return ALERT_TEXT.get(alert, f"History: {alert}")


def history_report(vault: Path, status_path: Path, *, check_push: bool = False) -> HistoryReport:
    """What an operator surface shows: git's own readiness plus what serve last reported."""
    ready = git.readiness(vault, check_push=check_push)
    status = read_status(status_path)
    return HistoryReport(
        tracked=ready["is_repo"],
        remote=ready["remote"],
        push_access=ready["push_access"],
        state=status.state if ready["is_repo"] else "untracked",
        alerts=list(status.alerts),
        unpushed=status.unpushed,
        diverged_ref=status.diverged_ref,
        last_error=status.last_error,
        refused=list(status.refused),
        checked_at=status.checked_at,
    )


def pending_paths(vault: Path, *, cap: int = SWEEP_CAP_BYTES) -> PendingPaths:
    """Every dirty path, sorted by why it is not in history yet."""
    pending = PendingPaths()
    if not git.is_repo(vault):
        return pending
    for entry in git.status(vault):
        if refused(entry.path):
            pending.refused.append(entry.path)
        elif entry.tracked:
            pending.tracked.append(entry.path)
        else:
            try:
                large = (vault / entry.path).stat().st_size > cap
            except OSError:
                large = False
            (pending.too_large if large else pending.untracked).append(entry.path)
    return pending


RESOLVE_HINT = (
    "fix the conflict markers in the named files, `git add` them, run `git rebase --continue` "
    "in the vault, then run `a2kay admin history_resolve` again"
)


def rebase_onto_upstream(vault: Path) -> HistoryResolveResult:
    """Put the local branch back on top of its upstream (operator only; the server must be
    stopped). Continues a rebase a human finished resolving; stops on a new conflict."""
    upstream = git.upstream(vault)
    if upstream is None:
        return HistoryResolveResult(state="no_remote", hint="the branch has no upstream to resolve against")
    identity = ("-c", f"user.name={COMMITTER.name}", "-c", f"user.email={COMMITTER.email}")
    if _rebasing(vault):
        if git.unmerged_paths(vault):
            return HistoryResolveResult(state="conflict", conflicted=git.unmerged_paths(vault), hint=RESOLVE_HINT)
        git.run_git(vault, *identity, "rebase", "--continue", check=False, env={"GIT_EDITOR": "true"})
    else:
        git.fetch(vault, upstream.split("/", 1)[0])
        if git.is_ancestor(vault, upstream, "HEAD"):
            return HistoryResolveResult(state="ok")
        git.run_git(vault, *identity, "rebase", upstream, check=False)
    if _rebasing(vault):
        return HistoryResolveResult(state="conflict", conflicted=git.unmerged_paths(vault), hint=RESOLVE_HINT)
    if not git.is_ancestor(vault, upstream, "HEAD"):
        return HistoryResolveResult(state="conflict", hint="the rebase did not complete; see `git status` in the vault")
    return HistoryResolveResult(state="ok")


def _rebasing(vault: Path) -> bool:
    git_dir = git.run_git(vault, "rev-parse", "--absolute-git-dir", check=False).strip()
    return bool(git_dir) and any((Path(git_dir) / name).exists() for name in ("rebase-merge", "rebase-apply"))


def pusher_for(layout: VaultLayout, **kwargs: Any) -> HistoryPusher:
    """The pusher for a vault layout, honouring ``A2KAY_HISTORY_REMOTE``."""
    return HistoryPusher(layout.vault_root, instance=layout.instance, status_path=layout.history_status_path, mode=remote_mode(), **kwargs)


def remote_mode(environ: dict[str, str] | None = None) -> RemoteMode:
    """``A2KAY_HISTORY_REMOTE``: ``auto`` (default) pushes when there is an upstream; ``off``
    keeps history local and contacts no remote (D15)."""
    import os  # noqa: PLC0415 — read at call time, so a test can set it

    value = (environ if environ is not None else dict(os.environ)).get("A2KAY_HISTORY_REMOTE", "auto").strip().lower()
    return "off" if value == "off" else "auto"


@dataclass
class _Memory:
    status: HistoryStatus = field(default_factory=HistoryStatus)
    blocked: Literal["auth", "diverged"] | None = None
    offline_since: datetime | None = None
    failures: int = 0
    next_attempt: datetime | None = None


class HistoryPusher:
    """Pushes one vault's history to its upstream; never writes to the working tree."""

    def __init__(
        self,
        vault: Path,
        *,
        instance: str,
        status_path: Path,
        mode: RemoteMode | str = "auto",
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        health: Callable[[], HistoryHealth] | None = None,
    ) -> None:
        self.vault = vault
        self.instance = instance
        self.status_path = status_path
        self.mode: RemoteMode = "off" if mode == "off" else "auto"
        self.clock = clock
        self.classify: Callable[[str], git.RemoteFailure] = git.classify_remote_failure
        self._health = health
        self._m = _Memory()

    # --- what the service asks ---------------------------------------------------

    def wants_push(self) -> bool:
        """True when there are commits to push and nothing a retry cannot fix is in the way."""
        if self.mode == "off" or self._m.blocked is not None or not self._ready():
            return False
        if self._m.next_attempt is not None and self.clock() < self._m.next_attempt:
            return False
        return self._ahead() > 0

    def mark_pending(self) -> HistoryStatus:
        return self._set("pending", unpushed=self._ahead())

    # --- operations ---------------------------------------------------------------

    def check_at_start(self) -> HistoryStatus:
        """Fetch once and name the state before the server's first commit (D11)."""
        if (early := self._early()) is not None:
            return early
        return self.fetch_and_check(timeout=_START_TIMEOUT)

    def fetch_and_check(self, *, timeout: float = 120) -> HistoryStatus:
        """Refresh the remote-tracking refs and notice divergence; touches no working file."""
        if (early := self._early()) is not None:
            return early
        upstream = git.upstream(self.vault)
        if upstream is None:  # _early() already answered for a branch with none
            return self._set("no_remote", unpushed=0)
        try:
            git.fetch(self.vault, upstream.split("/", 1)[0], timeout=timeout)
        except git.RemoteError as exc:
            return self._failed(exc)
        if not git.is_ancestor(self.vault, upstream, "HEAD"):
            return self._diverge(upstream)
        if self._m.blocked == "diverged":
            self._m.blocked = None  # resolved out of band (the operator rebased)
        ahead = self._ahead()
        return self._set("pending" if ahead else "ok", unpushed=ahead)

    def push_now(self) -> HistoryStatus:
        """One push attempt now. Clears an ``auth`` block: the operator may have fixed it."""
        if (early := self._early()) is not None:
            return early
        if self._m.blocked == "auth":
            self._m.blocked = None
        if self._m.blocked == "diverged":
            return self._m.status
        ahead = self._ahead()
        if ahead == 0:
            return self._set("ok", unpushed=0)
        try:
            git.push(self.vault)
        except git.RemoteError as exc:
            return self._failed(exc)
        self._m.offline_since = None
        self._m.failures = 0
        self._m.next_attempt = None
        return self._set("ok", unpushed=0)

    # --- internals ----------------------------------------------------------------

    def _ready(self) -> bool:
        return git.is_repo(self.vault) and git.upstream(self.vault) is not None

    def _early(self) -> HistoryStatus | None:
        if self.mode == "off":
            return self._set("off")
        if not git.is_repo(self.vault):
            return self._set("untracked")
        if git.upstream(self.vault) is None:
            return self._set("no_remote", unpushed=0)
        return None

    def _ahead(self) -> int:
        out = git.run_git(self.vault, "rev-list", "--count", "@{upstream}..HEAD", check=False).strip()
        return int(out) if out.isdigit() else 0

    def _failed(self, exc: git.RemoteError) -> HistoryStatus:
        reason = self.classify(str(exc))
        now = self.clock()
        if reason == "auth":
            self._m.blocked = "auth"
            return self._set("auth", last_error=str(exc), unpushed=self._ahead())
        if reason == "rejected":
            upstream = git.upstream(self.vault)
            if upstream is not None:
                try:
                    git.fetch(self.vault, upstream.split("/", 1)[0])
                except git.RemoteError as fetch_exc:
                    return self._failed(fetch_exc)
                if not git.is_ancestor(self.vault, upstream, "HEAD"):
                    return self._diverge(upstream)
        # offline, or anything git would answer differently next time: back off and retry.
        self._m.offline_since = self._m.offline_since or now
        self._m.failures += 1
        factor: int = 2 ** min(self._m.failures, 10)
        wait = min(PUSH_DELAY * factor, _BACKOFF_MAX)
        self._m.next_attempt = now + wait
        return self._set("offline", last_error=str(exc), unpushed=self._ahead())

    def _diverge(self, upstream: str) -> HistoryStatus:
        if self._m.blocked == "diverged":
            return self._set("diverged", unpushed=self._ahead())  # parked already; not again
        now = self.clock()
        ref = f"refs/heads/a2kay/diverged/{self.instance}/{now:%Y%m%d-%H%M}"
        try:
            git.push(self.vault, upstream.split("/", 1)[0], f"HEAD:{ref}")
        except git.RemoteError as exc:
            log.warning("history: could not park the diverged HEAD on %s: %s", ref, exc)
        self._m.blocked = "diverged"
        return self._set("diverged", diverged_ref=ref.removeprefix("refs/heads/"), unpushed=self._ahead())

    def _alerts(self, state: HistoryState, health: HistoryHealth | None) -> tuple[str, ...]:
        alerts: list[str] = []
        if state in ("auth", "diverged"):
            alerts.append(state)
        if state == "offline" and self._m.offline_since is not None and self.clock() - self._m.offline_since > OFFLINE_ALERT_AFTER:
            alerts.append("offline>24h")
        if health is not None and health.degraded:
            alerts.append("degraded")
        if health is not None and health.refused:
            alerts.append("refused")
        return tuple(alerts)

    def _set(
        self,
        state: HistoryState,
        *,
        unpushed: int | None = None,
        last_error: str | None = None,
        diverged_ref: str | None = None,
    ) -> HistoryStatus:
        health = self._health() if self._health is not None else None
        if health is not None and health.degraded and state in ("ok", "pending"):
            state = "degraded"
        if state == "ok":
            self._m.offline_since = None
        previous = self._m.status
        status = HistoryStatus(
            state=state,
            alerts=self._alerts(state, health),
            unpushed=previous.unpushed if unpushed is None else unpushed,
            unpushed_since=self._m.offline_since.isoformat() if self._m.offline_since else None,
            diverged_ref=(diverged_ref or previous.diverged_ref) if state == "diverged" else None,
            last_error=last_error if state in ("offline", "auth") else None,
            degraded=bool(health and health.degraded),
            refused=health.refused if health else (),
            checked_at=self.clock().isoformat(),
        )
        if status != previous:
            self._m.status = status
            try:
                self.status_path.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_text(self.status_path, status.to_json())
            except OSError:
                log.exception("history: could not write %s", self.status_path)
        return status


def head_commit_time(vault: Path) -> datetime | None:
    """When ``HEAD`` was committed, or None on an empty or missing repository."""
    out = git.run_git(vault, "log", "-1", "--format=%cI", check=False).strip()
    return datetime.fromisoformat(out) if out else None


def make_history_push_service(
    pusher: HistoryPusher,
    *,
    tick: float = 5.0,
    commit_time: Callable[[], datetime | None] | None = None,
) -> Callable[[Any], Coroutine[Any, Any, None]]:
    """Build the push service as one of serve's services: ``async def service(ctx)``."""
    last_commit = commit_time or (lambda: head_commit_time(pusher.vault))

    async def service(_ctx: Any) -> None:
        await asyncio.to_thread(pusher.check_at_start)
        last_fetch = pusher.clock()
        while True:
            try:
                now = pusher.clock()
                if await asyncio.to_thread(pusher.wants_push):
                    committed = await asyncio.to_thread(last_commit)
                    if committed is None or now - committed >= PUSH_DELAY:
                        await asyncio.to_thread(pusher.push_now)
                    else:
                        await asyncio.to_thread(pusher.mark_pending)
                if now - last_fetch >= FETCH_EVERY:
                    last_fetch = now
                    await asyncio.to_thread(pusher.fetch_and_check)
            except Exception:
                # The service outlives any one failure; the next tick tries again.
                log.exception("history push service: tick failed")
            await asyncio.sleep(tick)

    return service


__all__ = [
    "ALERT_TEXT",
    "FETCH_EVERY",
    "PUSH_DELAY",
    "HistoryPusher",
    "HistoryState",
    "HistoryStatus",
    "alert_text",
    "head_commit_time",
    "history_report",
    "make_history_push_service",
    "pending_paths",
    "pusher_for",
    "read_status",
    "rebase_onto_upstream",
    "remote_mode",
]
