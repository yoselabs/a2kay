"""A fictional ``~/.claude`` tree for the agent-session archive tests (anonymous stand-ins, never real transcripts)."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

SLUG = "-Users-robin-Workspaces-acme"


def write_session(home: Path, sid: str, *, turns: int = 2, slug: str = SLUG, mtime: float | None = None, under: str = "projects") -> Path:
    """``<under>/<slug>/<sid>.jsonl`` with ``turns`` lines (the seed tree has no ``projects`` level: ``under=""``)."""
    path = home / under / slug / f"{sid}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps({"type": "user", "n": n, "sid": sid}) + "\n" for n in range(turns)), encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def write_subagent(home: Path, sid: str, name: str = "agent-1", *, slug: str = SLUG, under: str = "projects") -> Path:
    path = home / under / slug / sid / "subagents" / f"{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"type":"assistant"}\n', encoding="utf-8")
    return path


def write_file_history(home: Path, sid: str, name: str = "abc123@v1") -> Path:
    path = home / "file-history" / sid / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("an earlier version of a file\n", encoding="utf-8")
    return path


def write_desktop(desktop: Path, cli_session_id: str, *, local: str = "local_0001") -> Path:
    path = desktop / "org-1" / "acct-1" / f"{local}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"sessionId": local, "cliSessionId": cli_session_id, "title": "A fictional chat"}), encoding="utf-8")
    return path
