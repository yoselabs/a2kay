"""A fictional ``~/.claude`` tree for the agent-session archive tests (anonymous stand-ins, never real transcripts)."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

import zstandard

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


def codex_id(n: int) -> str:
    """A fictional Codex session id (a uuid, as Codex names its rollouts)."""
    return f"01a00000-0000-7000-8000-{n:012d}"


def write_codex(
    home: Path,
    sid: str,
    *,
    originator: str = "Codex Desktop",
    prompts: tuple[str, ...] = ("Draft the release notes",),
    archived: bool = False,
) -> Path:
    """A Codex rollout: ``sessions/2026/11/25/rollout-<time>-<sid>.jsonl``, or ``archived_sessions/....jsonl.zst`` when ``archived``.

    Each prompt is a typed ``UserMessage`` plus the context Codex injects as user text (which is not the person's) and a reply.
    """
    meta = {
        "type": "session_meta",
        "timestamp": "2026-11-25T16:04:07.591Z",
        "payload": {"id": sid, "originator": originator, "cwd": "/work/acme"},
    }
    lines = [meta]
    for n, prompt in enumerate(prompts):
        at = f"2026-11-25T16:0{n + 4}:12.022Z"
        context = {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "# AGENTS.md instructions"}]}
        typed = {"type": "item_completed", "item": {"type": "UserMessage", "content": [{"type": "text", "text": prompt}]}}
        reply = {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": f"Done: {prompt}"}]}
        call = {"type": "function_call", "name": "shell", "arguments": json.dumps({"command": ["ls", "-la"]})}
        lines += [
            {"type": "response_item", "timestamp": at, "payload": context},
            {"type": "event_msg", "timestamp": at, "payload": typed},
            {"type": "response_item", "timestamp": at, "payload": call},
            {"type": "response_item", "timestamp": at, "payload": reply},
        ]
    data = "".join(json.dumps(line) + "\n" for line in lines).encode()
    if archived:
        path = home / "archived_sessions" / f"rollout-2026-11-25T19-04-07-{sid}.jsonl.zst"
        data = zstandard.ZstdCompressor().compress(data)
    else:
        path = home / "sessions" / "2026" / "11" / "25" / f"rollout-2026-11-25T19-04-07-{sid}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path
