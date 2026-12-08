"""What a later analysis needs from one session, read in one pass: harness and models, tokens used, how long, which commands.

The archive keeps every byte; this is the small, queryable copy beside it (``facts/<session id>/<snapshot sha256>.json``), written for
every session a snapshot is built for, whoever started it. Cost is tokens, never dollars: a price changes, a token count does not, so a
dated price table turns one into the other when someone asks. Reasoning text stays in the archive; the facts count its blocks and sizes.

Claude Code writes a message's ``usage`` again on every line the message is split into, so usage is counted once per message id.
Each transcript is read at the size recorded when the session was found, so the facts describe exactly the snapshot they sit beside.
"""

from __future__ import annotations

import io
import json
import re
from collections import Counter
from typing import IO, TYPE_CHECKING, cast

import zstandard

from a2kay.packs.agent_sessions.projects import remote_of

if TYPE_CHECKING:
    from collections.abc import Iterator

    from a2kay.packs.agent_sessions.discover import Session, SessionFile

FACTS_VERSION = 1

_COMMAND = re.compile(r"<command-name>\s*(/[^<\s]+)\s*</command-name>")
_DESKTOP_KEYS = ("model", "effort", "permissionMode", "title", "branch", "createdAt", "lastActivityAt", "completedTurns")


def extract_facts(session: Session) -> dict[str, object]:
    """The facts of ``session`` as the snapshot of it holds them (a plain JSON-able dict, key order fixed by ``put_facts``)."""
    acc = _Codex() if session.source == "codex" else _Claude()
    for file in session.files:
        acc.feed(file)
    facts = acc.facts(session)
    cwd = facts.get("cwd")
    # another machine's folder is not on this disk
    facts["remote"] = remote_of(cwd if isinstance(cwd, str) else None) if session.machine is None else None
    if session.machine is not None:
        facts["machine"] = session.machine
    return facts


# --- shared helpers ------------------------------------------------------------------------------------------------


def _lines(file: SessionFile) -> Iterator[dict[str, object]]:
    """The file's JSON lines, up to its recorded size; a line that is not JSON (a cut write) is skipped."""
    with file.path.open("rb") as raw:
        stream: IO[bytes]
        if file.path.suffix == ".zst":
            reader = zstandard.ZstdDecompressor().stream_reader(raw)
            stream = io.BufferedReader(cast("io.RawIOBase", reader))
            left = None
        else:
            stream, left = raw, file.size
        for line in stream:
            if left is not None:
                left -= len(line)
                if left < 0:
                    return
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                yield cast("dict[str, object]", entry)


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _dict(value: object) -> dict[str, object]:
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


class _Acc:
    """What both harnesses add up."""

    def __init__(self) -> None:
        self.entrypoint: str | None = None
        self.versions: set[str] = set()
        self.efforts: set[str] = set()
        self.cwd: str | None = None
        self.branch: str | None = None
        self.first_at: str | None = None
        self.last_at: str | None = None
        self.active_ms = 0
        self.owner_turns = 0
        self.assistant_messages = 0
        self.tools: Counter[str] = Counter()
        self.commands: Counter[str] = Counter()
        self.skills: Counter[str] = Counter()
        self.models: dict[str, Counter[str]] = {}
        self.reasoning = Counter({"blocks": 0, "with_text": 0, "text_chars": 0, "opaque_chars": 0})

    def stamp(self, entry: dict[str, object]) -> None:
        at = _text(entry.get("timestamp"))
        if at is not None:
            self.first_at = min(self.first_at or at, at)
            self.last_at = max(self.last_at or at, at)

    def tokens(self, model: str, counts: dict[str, int], *, messages: int = 1) -> None:
        bucket = self.models.setdefault(model, Counter())
        bucket["messages"] += messages
        for name, value in counts.items():
            bucket[name] += value

    def _common(self, session: Session, harness: str) -> dict[str, object]:
        return {
            "facts_version": FACTS_VERSION,
            "session": session.id,
            "harness": harness,
            "entrypoint": self.entrypoint,
            "versions": sorted(self.versions),
            "efforts": sorted(self.efforts),
            "started_at": self.first_at,
            "ended_at": self.last_at,
            "active_ms": self.active_ms,
            "turns": {"owner": self.owner_turns, "assistant": self.assistant_messages},
            "models": {m: dict(sorted(c.items())) for m, c in sorted(self.models.items())},
            "tools": dict(sorted(self.tools.items())),
            "commands": dict(sorted(self.commands.items())),
            "skills": dict(sorted(self.skills.items())),
            "reasoning": dict(self.reasoning),
            "cwd": self.cwd,
            "branch": self.branch,
        }


# --- Claude Code / Claude Desktop ----------------------------------------------------------------------------------


class _Claude(_Acc):
    def __init__(self) -> None:
        super().__init__()
        self.usage: dict[str, tuple[str, dict[str, int]]] = {}  # message id -> (model, usage): the last line of a message wins
        self.compactions = 0
        self.api_errors = 0
        self.subagents = 0
        self.desktop: dict[str, object] = {}

    def feed(self, file: SessionFile) -> None:
        if file.arcname.startswith("desktop/"):
            self._desktop(file)
        elif file.path.suffix == ".jsonl":
            if "/subagents/" in file.arcname:
                self.subagents += 1
            for entry in _lines(file):
                self._entry(entry)

    def _desktop(self, file: SessionFile) -> None:
        try:
            record = _dict(json.loads(file.path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return
        self.desktop = {k: record[k] for k in _DESKTOP_KEYS if record.get(k) not in (None, "")}

    def _entry(self, entry: dict[str, object]) -> None:
        self.stamp(entry)
        self.entrypoint = self.entrypoint or _text(entry.get("entrypoint"))
        self.cwd = self.cwd or _text(entry.get("cwd"))
        self.branch = self.branch or _text(entry.get("gitBranch"))
        if (version := _text(entry.get("version"))) is not None:
            self.versions.add(version)
        if (effort := _text(entry.get("effort"))) is not None:
            self.efforts.add(effort)
        kind = entry.get("type")
        if kind == "system":
            subtype = entry.get("subtype")
            self.active_ms += _int(entry.get("durationMs")) if subtype == "turn_duration" else 0
            self.compactions += subtype == "compact_boundary"
            self.api_errors += subtype == "api_error"
        elif kind == "user" and not entry.get("isMeta"):
            self._user(entry)
        elif kind == "assistant":
            self._assistant(entry)

    def _user(self, entry: dict[str, object]) -> None:
        content = _dict(entry.get("message")).get("content")
        text = content if isinstance(content, str) else " ".join(_block_texts(content))
        for command in _COMMAND.findall(text):
            self.commands[command] += 1
        if text.strip() and not entry.get("isSidechain"):
            self.owner_turns += 1

    def _assistant(self, entry: dict[str, object]) -> None:
        message = _dict(entry.get("message"))
        mid, model = _text(message.get("id")), _text(message.get("model")) or "unknown"
        if mid is not None and isinstance(message.get("usage"), dict):
            self.usage[mid] = (model, _claude_usage(_dict(message["usage"])))
        content = message.get("content")
        for block in cast("list[object]", content) if isinstance(content, list) else []:
            self._block(_dict(block))

    def _block(self, block: dict[str, object]) -> None:
        kind = block.get("type")
        if kind == "tool_use":
            name = _text(block.get("name")) or "tool"
            self.tools[name] += 1
            if name == "Skill" and (skill := _text(_dict(block.get("input")).get("skill"))) is not None:
                self.skills[skill] += 1
        elif kind in {"thinking", "redacted_thinking"}:
            text = block.get("thinking") if isinstance(block.get("thinking"), str) else ""
            opaque = block.get("signature") or block.get("data") or ""
            self.reasoning["blocks"] += 1
            self.reasoning["with_text"] += bool(text.strip())
            self.reasoning["text_chars"] += len(text)
            self.reasoning["opaque_chars"] += len(opaque) if isinstance(opaque, str) else 0

    def facts(self, session: Session) -> dict[str, object]:
        for model, counts in self.usage.values():
            self.tokens(model, counts)
        self.assistant_messages = len(self.usage)
        harness = "claude"
        facts = self._common(session, harness)
        facts |= {"compactions": self.compactions, "api_errors": self.api_errors, "subagents": self.subagents}
        if self.desktop:
            facts["desktop"] = dict(sorted(self.desktop.items()))
        return facts


def _block_texts(content: object) -> list[str]:
    if not isinstance(content, list):
        return []
    return [str(_dict(b).get("text", "")) for b in cast("list[object]", content) if _dict(b).get("type") == "text"]


def _claude_usage(usage: dict[str, object]) -> dict[str, int]:
    return {
        "input": _int(usage.get("input_tokens")),
        "output": _int(usage.get("output_tokens")),
        "cache_read": _int(usage.get("cache_read_input_tokens")),
        "cache_write": _int(usage.get("cache_creation_input_tokens")),
    }


# --- Codex ---------------------------------------------------------------------------------------------------------


class _Codex(_Acc):
    def __init__(self) -> None:
        super().__init__()
        self.model = "unknown"  # the model of the turn in progress: Codex states it in each ``turn_context``
        self.turns = 0

    def feed(self, file: SessionFile) -> None:
        for entry in _lines(file):
            self._entry(entry)

    def _entry(self, entry: dict[str, object]) -> None:
        self.stamp(entry)
        kind, payload = entry.get("type"), _dict(entry.get("payload"))
        item = payload.get("type")
        if kind == "session_meta":
            self.entrypoint = self.entrypoint or _text(payload.get("originator"))
            self.cwd = self.cwd or _text(payload.get("cwd"))
            self.branch = self.branch or _text(_dict(payload.get("git")).get("branch"))
            if (version := _text(payload.get("cli_version"))) is not None:
                self.versions.add(version)
        elif kind == "turn_context":
            self.model = _text(payload.get("model")) or self.model
            if (effort := _text(payload.get("effort"))) is not None:
                self.efforts.add(effort)
        elif kind == "token_usage_record":
            self.tokens(self.model, _codex_usage(_dict(payload.get("usage"))), messages=1)
        elif kind == "event_msg":
            self._event(item, payload)
        elif kind == "response_item":
            self._response(item, payload)

    def _event(self, item: object, payload: dict[str, object]) -> None:
        if item == "task_complete":
            self.active_ms += _int(payload.get("duration_ms"))
        elif item == "item_completed" and _dict(payload.get("item")).get("type") == "UserMessage":
            self.owner_turns += 1

    def _response(self, item: object, payload: dict[str, object]) -> None:
        if item == "message" and payload.get("role") == "assistant":
            self.assistant_messages += 1
        elif item in {"function_call", "custom_tool_call"}:
            self.tools[_text(payload.get("name")) or "tool"] += 1
        elif item == "reasoning":
            has_text = bool(payload.get("summary") or payload.get("content"))
            encrypted = payload.get("encrypted_content")
            self.reasoning["blocks"] += 1
            self.reasoning["with_text"] += has_text
            self.reasoning["opaque_chars"] += len(encrypted) if isinstance(encrypted, str) else 0

    def facts(self, session: Session) -> dict[str, object]:
        return self._common(session, "codex")


def _codex_usage(usage: dict[str, object]) -> dict[str, int]:
    return {
        "input": _int(usage.get("input_tokens")),
        "output": _int(usage.get("output_tokens")),
        "cache_read": _int(usage.get("cached_input_tokens")),
        "cache_write": _int(usage.get("cache_write_input_tokens")),
        "reasoning": _int(usage.get("reasoning_output_tokens")),
    }


def facts_json(facts: dict[str, object]) -> bytes:
    """The bytes put in the store: the same facts always make the same bytes."""
    return json.dumps(facts, sort_keys=True, ensure_ascii=False).encode()
