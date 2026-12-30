from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Literal

import git_porcelain as git

from a2kay.core.writes.read_only import SYNC_PRINCIPAL
from a2kay.services.history.sync.status import HistoryStatus

if TYPE_CHECKING:
    from pathlib import Path

RemoteMode = Literal["auto", "off"]


def remote_mode(environ: dict[str, str] | None = None) -> RemoteMode:
    value = (environ if environ is not None else dict(os.environ)).get("A2KAY_HISTORY_REMOTE", "auto").strip().lower()
    return "off" if value == "off" else "auto"


def head_commit_time(vault: Path) -> datetime | None:
    out = git.try_git(vault, "log", "-1", "--format=%cI", ambient=os.environ).strip()
    return datetime.fromisoformat(out) if out else None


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
