"""What the operator surfaces show of the sync: the history report, the pending paths and a sync's result."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import git_porcelain as git

from a2kay.services.history.commits import SWEEP_CAP_BYTES, refused
from a2kay.services.history.sync.lock import LOCK_HINT
from a2kay.services.history.sync.status import read_status_for_surface
from a2kay.services.history.write_lock import git_write_lock
from a2kay.wire.models import HistoryReport, HistorySyncResult, PendingPaths

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.services.history.sync.status import HistoryStatus


def history_report(vault: Path, status_path: Path, *, check_push: bool = False) -> HistoryReport:
    """What an operator surface shows: git's own readiness plus what serve last reported."""
    ready = git.readiness(vault, check_push=check_push, ambient=os.environ)
    status = read_status_for_surface(status_path)
    return HistoryReport(
        tracked=ready["is_repo"],
        remote=ready["remote"],
        push_access=ready["push_access"],
        state=status.state if ready["is_repo"] else "untracked",
        alerts=list(status.alerts),
        unpushed=status.unpushed,
        conflicted=list(status.conflicted),
        last_error=status.last_error,
        refused=list(status.refused),
        checked_at=status.checked_at,
        synced_at=status.synced_at,
    )


def pending_paths(vault: Path, *, cap: int = SWEEP_CAP_BYTES) -> PendingPaths:
    """Every dirty path, sorted by why it is not in history yet."""
    pending = PendingPaths()
    if not git.is_repo(vault):
        return pending
    # `git status` rewrites the index when it can: it waits for a2kay's writers.
    with git_write_lock(vault):
        entries = git.status(vault, ambient=os.environ)
    for entry in entries:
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


def sync_result(status: HistoryStatus) -> HistorySyncResult:
    """What `a2kay sync` prints, from the status a sync wrote."""
    hints = {
        "conflict": LOCK_HINT,
        "blocked": "a local file is in the way of the merge; move or commit it, then run `a2kay sync`",
        "offline": "the remote is unreachable; the server keeps retrying",
        "auth": "the remote refused the credentials; fix them, then run `a2kay sync`",
    }
    return HistorySyncResult(
        state=status.state,
        merge=status.merge,
        pushed=status.state == "ok" and status.unpushed == 0,
        conflicted=list(status.conflicted),
        last_error=status.last_error,
        hint=hints.get(status.state),
    )
