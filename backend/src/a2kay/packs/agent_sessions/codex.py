"""Read one Codex rollout (``rollout-<time>-<id>.jsonl``, or its archived ``.jsonl.zst``) into the same turns as a Claude transcript.

What counts: what the person typed (the ``UserMessage`` items, never the context Codex injects as user text), the agent's own
messages, and one line per tool call. Reasoning, tool output and token accounting stay in the archive. A turn's offset is the byte
offset of its line in the rollout (in the decompressed stream, for an archived one). Who started it is the ``originator`` in the
first line: ``codex_exec`` is a program (a script, another agent) running Codex, so it is archived and never imported.
"""

from __future__ import annotations

import io
import json
from contextlib import contextmanager
from typing import IO, TYPE_CHECKING, cast

import zstandard

from a2kay.packs.agent_sessions.transcript import TURN_CHARS, Role, Transcript, Turn, clip, json_line, text_or_none, tool_line

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


@contextmanager
def _open(path: Path) -> Generator[IO[bytes]]:
    with path.open("rb") as raw:
        if path.suffix == ".zst":
            with zstandard.ZstdDecompressor().stream_reader(raw) as stream:
                yield io.BufferedReader(cast("io.RawIOBase", stream))  # a zstd stream has no lines of its own
        else:
            yield raw


def peek_originator(path: Path) -> str | None:
    """The ``originator`` of the rollout's first line (``session_meta``); reads one line."""
    with _open(path) as fh:
        meta = json_line(fh.readline()).get("payload")
    return text_or_none(meta.get("originator")) if isinstance(meta, dict) else None


def read_codex(path: Path) -> Transcript:
    """Parse the whole rollout. A line that is not JSON is skipped: a rollout being written may end mid-line."""
    sid, originator, cwd, branch, first_human, last_at = (
        path.name.removesuffix(".zst").removesuffix(".jsonl")[-36:],
        None,
        None,
        None,
        None,
        None,
    )
    turns: list[Turn] = []
    offset = 0
    with _open(path) as fh:
        for raw in fh:
            at_offset, offset = offset, offset + len(raw)
            entry = json_line(raw)
            if not entry:
                continue
            stamp = text_or_none(entry.get("timestamp"))
            last_at = stamp or last_at
            payload: dict[str, object] = entry.get("payload") if isinstance(entry.get("payload"), dict) else {}
            if entry.get("type") == "session_meta":
                sid = text_or_none(payload.get("id")) or sid
                originator = originator or text_or_none(payload.get("originator"))
                cwd = cwd or text_or_none(payload.get("cwd"))
                git = payload.get("git")
                branch = branch or (text_or_none(git.get("branch")) if isinstance(git, dict) else None)
                continue
            for role, text in _turns(entry.get("type"), payload):
                if role == "owner" and first_human is None:
                    first_human = stamp
                turns.append(Turn(at_offset, role, text, stamp))
    return Transcript(sid, originator, cwd, branch, first_human, last_at, tuple(turns))


def _turns(kind: object, payload: dict[str, object]) -> list[tuple[Role, str]]:
    item_kind = payload.get("type")
    turn: tuple[Role, str] | None = None
    if kind == "event_msg" and item_kind == "item_completed":
        item = payload.get("item")
        if isinstance(item, dict) and item.get("type") == "UserMessage":
            turn = ("owner", " ".join(_texts(item.get("content"))))
    elif kind == "response_item":
        if item_kind == "message" and payload.get("role") == "assistant":
            turn = ("agent", " ".join(_texts(payload.get("content"))))
        elif item_kind == "function_call":
            turn = ("tool", tool_line({"name": payload.get("name"), "input": _arguments(payload.get("arguments"))}))
        elif item_kind == "custom_tool_call":
            turn = ("tool", tool_line({"name": payload.get("name"), "input": {"input": payload.get("input")}}))
    if turn is None or not turn[1].strip():
        return []
    return [(turn[0], clip(turn[1], TURN_CHARS))] if turn[0] != "tool" else [turn]


def _texts(content: object) -> list[str]:
    """The text blocks of a message: ``text`` (what a person typed), ``input_text`` and ``output_text``."""
    if isinstance(content, str):
        return [content]
    if not isinstance(content, list):
        return []
    found: list[str] = []
    for block in cast("list[object]", content):
        if isinstance(block, dict):
            entry = cast("dict[str, object]", block)
            text = entry.get("text")
            if str(entry.get("type", "")).lower() in {"text", "input_text", "output_text"} and isinstance(text, str):
                found.append(text)
    return found


def _arguments(raw: object) -> dict[str, object]:
    """A function call's arguments arrive as a JSON string; a command given as a list reads as one line."""
    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return {}
    if not isinstance(value, dict):
        return {}
    args = cast("dict[str, object]", value)
    return {k: " ".join(map(str, v)) if isinstance(v, list) else v for k, v in args.items()}
