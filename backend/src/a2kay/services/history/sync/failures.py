from __future__ import annotations

import logging
from dataclasses import replace
from datetime import timedelta
from typing import TYPE_CHECKING

from a2kay.wire.models.admin import SyncFailure

if TYPE_CHECKING:
    from datetime import datetime

    import git_porcelain as git

    from a2kay.services.history.sync.status import HistoryState, HistoryStatus
    from a2kay.services.history.sync.support import Memory

log = logging.getLogger(__name__)

_PHRASES = (
    "authentication failed",
    "permission denied",
    "could not resolve host",
    "connection refused",
    "connection timed out",
    "no route to host",
    "connection reset",
    "non-fast-forward",
    "fetch first",
    "unable to access",
    "early eof",
    "rpc failed",
    "would be overwritten by merge",
    "record sync requires a clean index and working tree",
    "owner must reconcile settings on both sides",
    "written by a newer a2kay",
)


def safe_reason(category: str, message: str) -> str:
    phrases = tuple(phrase for phrase in _PHRASES if phrase in message.lower())
    return ": ".join((category, "; ".join(phrases))) if phrases else category


def record(status: HistoryStatus, category: str, message: str, time: str) -> HistoryStatus:
    reason = safe_reason(category, message)
    failure = SyncFailure(time=time, state=category, reason=reason)
    log.warning("history sync failure: %s", reason)
    return replace(status, failures=(*status.failures, failure)[-10:], failure_count=status.failure_count + 1)


def remote_state(memory: Memory, category: git.RemoteFailure, now: datetime, *, unreachable: bool) -> HistoryState:
    if category == "auth":
        memory.auth_blocked = True
        return "auth"
    if category == "rejected":
        memory.needs_sync = True
        return "pending"
    memory.offline_since = memory.offline_since or now
    memory.failures += 1
    wait = min(timedelta(seconds=30) * 2 ** min(memory.failures, 10), timedelta(minutes=15))
    memory.next_attempt = now + wait
    state = "offline" if unreachable else "failed"
    log.warning("history sync: %s; next attempt in %s", state, wait)
    return state


def preserve(status: HistoryStatus, stored: HistoryStatus) -> HistoryStatus:
    return (
        replace(status, failures=stored.failures, failure_count=stored.failure_count)
        if stored.failure_count > status.failure_count
        else status
    )


def merge_failure(status: HistoryStatus, message: str, time: str, *, held: bool) -> HistoryStatus:
    return status if held else record(status, "conflict", message, time)
