from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Literal

import git_porcelain as git

from a2kay.core.vault.vault_format import FORMAT_FILE, VAULT_FORMAT, format_problem, parse_format, read_format
from a2kay.core.writes.read_only import SYNC_PRINCIPAL
from a2kay.services.history.sync.status import HistoryStatus

if TYPE_CHECKING:
    from pathlib import Path

RemoteMode = Literal["auto", "off"]

TRANSFER_TIMEOUT = 3600.0
STALLED_TRANSFER: dict[str, str] = {"http.lowSpeedLimit": "1", "http.lowSpeedTime": "600"}
_NETWORK_FAILURE = re.compile(
    r"no such host|dial tcp|i/o timeout|no route to host|connection reset|hung up unexpectedly|early eof|"
    r"tls handshake|operation too slow|rpc failed",
    re.IGNORECASE,
)


def unreachable(reason: git.RemoteFailure, message: str) -> bool:
    return reason == "offline" or (reason == "other" and _NETWORK_FAILURE.search(message) is not None)


def remote_mode(environ: dict[str, str] | None = None) -> RemoteMode:
    value = (environ if environ is not None else dict(os.environ)).get("A2KAY_HISTORY_REMOTE", "auto").strip().lower()
    return "off" if value == "off" else "auto"


def head_commit_time(vault: Path) -> datetime | None:
    out = git.try_git(vault, "log", "-1", "--format=%cI", ambient=os.environ).strip()
    return datetime.fromisoformat(out) if out else None


def local_format_problem(vault: Path) -> str | None:
    recorded = read_format(vault)
    return format_problem(recorded) if recorded is not None and recorded > VAULT_FORMAT else None


def upstream_format_problem(vault: Path) -> str | None:
    upstream = git.upstream(vault, ambient=os.environ)
    if upstream is None:
        return None
    text = git.try_git(vault, "show", f"{upstream}:.a2kay/{FORMAT_FILE}", ambient=os.environ)
    recorded = parse_format(text)
    return format_problem(recorded) if recorded is not None and recorded > VAULT_FORMAT else None


@dataclass
class Memory:
    status: HistoryStatus = field(default_factory=HistoryStatus)
    auth_blocked: bool = False
    needs_sync: bool = False
    offline_since: datetime | None = None
    failures: int = 0
    next_attempt: datetime | None = None


def split_upstream(upstream: str | None) -> tuple[str, str | None]:
    remote, _, branch = (upstream or "origin/").partition("/")
    return remote, branch or None


class FormatRefusedError(Exception):
    pass


def sync_identity() -> git.Identity:
    return git.Identity(SYNC_PRINCIPAL, f"{SYNC_PRINCIPAL}@a2kay.invalid")
