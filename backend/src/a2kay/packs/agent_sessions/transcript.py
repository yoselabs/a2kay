from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast

if TYPE_CHECKING:
    from pathlib import Path

HUMAN_ENTRYPOINTS = frozenset({"cli", "claude-desktop", "vscode", "jetbrains", "Codex Desktop", "codex_cli_rs", "codex_vscode"})

_PEEK_LINES = 300
TURN_CHARS = 2_000
_TOOL_CHARS = 100
_SUMMARY_KEYS = ("command", "cmd", "input", "file_path", "path", "pattern", "query", "url", "description", "prompt", "ref", "text")

Role = Literal["owner", "agent", "tool"]


@dataclass(frozen=True)
class Turn:
    offset: int
    role: Role
    text: str
    at: str | None


@dataclass(frozen=True)
class Transcript:
    session_id: str
    entrypoint: str | None
    cwd: str | None
    branch: str | None
    first_human_at: str | None
    last_at: str | None
    turns: tuple[Turn, ...]

    @property
    def human_started(self) -> bool:
        return self.entrypoint in HUMAN_ENTRYPOINTS and self.first_human_at is not None


def peek_entrypoint(path: Path) -> str | None:
    with path.open("rb") as fh:
        for _, line in zip(range(_PEEK_LINES), fh, strict=False):
            entry = json_line(line)
            if isinstance(entry.get("entrypoint"), str):
                return entry["entrypoint"]
    return None


def read_transcript(path: Path) -> Transcript:
    sid, entrypoint, cwd, branch, first_human, last_at = path.stem, None, None, None, None, None
    turns: list[Turn] = []
    offset = 0
    with path.open("rb") as fh:
        for raw in fh:
            at_offset, offset = offset, offset + len(raw)
            entry = json_line(raw)
            if not entry:
                continue
            entrypoint = entrypoint or text_or_none(entry.get("entrypoint"))
            cwd = cwd or text_or_none(entry.get("cwd"))
            branch = branch or text_or_none(entry.get("gitBranch"))
            stamp = text_or_none(entry.get("timestamp"))
            last_at = stamp or last_at
            if entry.get("isSidechain") or entry.get("isMeta"):
                continue
            for role, text in _turns(entry):
                if role == "owner" and first_human is None:
                    first_human = stamp
                turns.append(Turn(at_offset, role, text, stamp))
    return Transcript(sid, entrypoint, cwd, branch, first_human, last_at, tuple(turns))


def _turns(entry: dict[str, object]) -> list[tuple[Role, str]]:
    kind = entry.get("type")
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if kind == "user":
        text = content if isinstance(content, str) else " ".join(_texts(content))
        return [("owner", clip(text, TURN_CHARS))] if text.strip() else []
    if kind == "assistant" and isinstance(content, list):
        out: list[tuple[Role, str]] = []
        blocks: list[object] = list(content)
        for block in blocks:
            if not isinstance(block, dict):
                continue
            block = cast("dict[str, object]", block)
            if block.get("type") == "text" and str(block.get("text", "")).strip():
                out.append(("agent", clip(str(block["text"]), TURN_CHARS)))
            elif block.get("type") == "tool_use":
                out.append(("tool", tool_line(block)))
        return out
    return []


def _texts(content: object) -> list[str]:
    if not isinstance(content, list):
        return []
    texts: list[str] = []
    for block in cast("list[object]", content):
        if isinstance(block, dict):
            entry = cast("dict[str, object]", block)
            if entry.get("type") == "text":
                texts.append(str(entry.get("text", "")))
    return texts


def tool_line(block: dict[str, object]) -> str:
    args = block.get("input")
    summary = ""
    if isinstance(args, dict):
        picked = next((args[k] for k in _SUMMARY_KEYS if isinstance(args.get(k), str)), None)
        values: list[object] = list(args.values())
        summary = picked if picked is not None else next((v for v in values if isinstance(v, str)), "")
    return f"{block.get('name', 'tool')}: {clip(' '.join(summary.split()), _TOOL_CHARS)}".rstrip(": ")


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rstrip() + " …"


def text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def json_line(raw: bytes) -> dict[str, object]:
    try:
        value = json.loads(raw)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}
