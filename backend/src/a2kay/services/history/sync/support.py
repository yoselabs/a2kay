from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import git_porcelain as git

from a2kay.core.writes.read_only import SYNC_PRINCIPAL
from a2kay.services.history.sync.status import HistoryStatus

if TYPE_CHECKING:
    from datetime import datetime
    from pathlib import Path


@dataclass
class Memory:
    status: HistoryStatus = field(default_factory=HistoryStatus)
    auth_blocked: bool = False
    needs_sync: bool = False
    offline_since: datetime | None = None
    failures: int = 0
    next_attempt: datetime | None = None


REMOTE_LOCKS: dict[Path, threading.Lock] = {}
REMOTE_LOCKS_GUARD = threading.Lock()


def remote_lock(vault: Path) -> threading.Lock:
    with REMOTE_LOCKS_GUARD:
        return REMOTE_LOCKS.setdefault(vault.resolve(), threading.Lock())


def split_upstream(upstream: str | None) -> tuple[str, str | None]:
    remote, _, branch = (upstream or "origin/").partition("/")
    return remote, branch or None


class FormatRefusedError(Exception):
    pass


def sync_identity() -> git.Identity:
    return git.Identity(SYNC_PRINCIPAL, f"{SYNC_PRINCIPAL}@a2kay.invalid")
