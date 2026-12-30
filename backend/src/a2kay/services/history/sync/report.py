from __future__ import annotations

import os
from typing import TYPE_CHECKING

import git_porcelain as git

from a2kay.core.calls.call_context import CLI_PRINCIPAL, current_call
from a2kay.services.history.commits import SWEEP_CAP_BYTES, refused
from a2kay.services.history.sync.disclosure import disclose_files
from a2kay.services.history.sync.lock import LOCK_HINT
from a2kay.services.history.sync.status import alert_text, read_status_for_surface
from a2kay.services.history.write_lock import git_write_lock
from a2kay.wire.models import HistoryReport, HistorySyncResult, PendingPaths

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.graph.store import GraphReads
    from a2kay.services.history.sync.status import HistoryStatus


def history_report(
    vault: Path,
    status_path: Path,
    *,
    check_push: bool = False,
    graph: GraphReads | None = None,
    schemas: Mapping[str, EntityType] | None = None,
) -> HistoryReport:
    ready = git.readiness(vault, check_push=check_push, ambient=os.environ)
    status = read_status_for_surface(status_path)
    call = current_call()
    if call is None or call.principal == CLI_PRINCIPAL:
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
            failures=list(status.failures),
            failure_count=status.failure_count,
        )
    files = disclose_files(vault, status.conflicted, graph, schemas)
    return HistoryReport(
        tracked=ready["is_repo"],
        remote=ready["remote"],
        push_access=ready["push_access"],
        state=status.state if ready["is_repo"] else "untracked",
        alerts=[*(alert_text(alert) for alert in status.alerts), *([files.summary] if files.count else [])],
        unpushed=status.unpushed,
        conflicted=list(files.named),
        last_error="sync failed; the owner should inspect local history" if status.last_error else None,
        refused=list(disclose_files(vault, status.refused, graph, schemas).named),
        checked_at=status.checked_at,
        synced_at=status.synced_at,
        failures=list(status.failures),
        failure_count=status.failure_count,
    )


def pending_paths(
    vault: Path, *, cap: int = SWEEP_CAP_BYTES, graph: GraphReads | None = None, schemas: Mapping[str, EntityType] | None = None
) -> PendingPaths:
    pending = PendingPaths()
    if not git.is_repo(vault):
        return pending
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
    call = current_call()
    if call is None or call.principal == CLI_PRINCIPAL:
        return pending
    return PendingPaths(
        tracked=list(disclose_files(vault, pending.tracked, graph, schemas).named),
        untracked=list(disclose_files(vault, pending.untracked, graph, schemas).named),
        too_large=list(disclose_files(vault, pending.too_large, graph, schemas).named),
        refused=list(disclose_files(vault, pending.refused, graph, schemas).named),
    )


def sync_result(status: HistoryStatus) -> HistorySyncResult:
    hints = {
        "conflict": (
            f"{status.last_error}; reconcile and commit the two sides by hand, then sync again" if status.last_error else LOCK_HINT
        ),
        "blocked": status.last_error or "a local file is in the way of the merge; move or commit it, then run `a2kay sync`",
        "offline": "the remote is unreachable; the server keeps retrying",
        "failed": f"the sync failed on this machine, not for lack of network: {status.last_error}; the server keeps retrying",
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
