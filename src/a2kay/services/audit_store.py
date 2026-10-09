"""AuditStore — the audit log as rotated JSON lines (``audit.jsonl``; ADR 0011, lean-logs).

One line per verb invocation (MCP or CLI), appended by the owner process only. Bodies and
binaries are redacted before reaching this layer. Not derived: a lost file is lost logging.

- **Codec.** :class:`AuditEntry` is the line: ``model_dump_json`` out, ``model_validate_json``
  in, fields in declaration order. ``ts`` is UTC ISO 8601 and reads back UTC-aware.
- **The file.** The shelf's ``jsonl-log``: one flushed line per entry, rotation before an
  append would pass :data:`ROTATE_BYTES` (at most :data:`KEEP` files, a line never split),
  newest file first, a missing file or a line that does not parse skipped. A ``read_only``
  store (a CLI reader beside the owner) reads and never appends.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Self

from jsonl_log import JsonlLog, LogClosedError, read
from pydantic import BaseModel, Field, field_validator

from a2kay.core.json_util import json_fallback

if TYPE_CHECKING:
    from pathlib import Path

#: 3 adds ``exposed`` and ``consent`` (entity-sensitivity D12).
SCHEMA_VERSION = 3

#: The size a file may reach before the next append rotates it: 5 MiB.
ROTATE_BYTES = 5 * 1024 * 1024

#: How many files are kept: ``audit.jsonl`` and ``audit.jsonl.1`` … ``.4``.
KEEP = 5


class AuditEntry(BaseModel):
    """One audit line. The model is the codec: field order is the line's key order."""

    ts: datetime = Field(default_factory=lambda: datetime.now(UTC))
    instance: str = "default"
    principal: str | None = None
    session_id: str | None = None
    verb: str
    args_redacted: dict[str, Any]  # captured verb kwargs (wire envelope) — A2K-NO-DICT-STR-ANY disabled by design
    result: str  # 'ok' | 'warn:<reason>' | 'error:<reason>'
    latency_ms: int
    trace_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    schema_version: int = SCHEMA_VERSION
    #: The private and restricted refs the response carried, each with its level; absent
    #: for a call that carried none (the norm).
    exposed: list[dict[str, str]] | None = None
    #: How sensitive content was let through: ``agent`` (a private opt-in), ``user`` (the
    #: owner approved) or ``declined``; absent when nothing was asked.
    consent: str | None = None

    @field_validator("ts", mode="after")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

    def line(self) -> bytes:
        return (
            self.model_dump_json(fallback=json_fallback, exclude_none=False, exclude={"exposed", "consent"} - self._present()).encode()
            + b"\n"
        )

    def _present(self) -> set[str]:
        """The sensitivity members this line carries; the others are left off the line."""
        return {name for name in ("exposed", "consent") if getattr(self, name) is not None}


class AuditStore:
    """The audit log for one instance. Append-only at the application level."""

    def __init__(self, log: JsonlLog) -> None:
        self._log = log

    @classmethod
    def open(cls, path: Path | str, *, read_only: bool = False) -> AuditStore:
        """The log at ``path``. ``read_only`` (a reader beside the owner) never appends."""
        return cls(JsonlLog.open(path, rotate_bytes=ROTATE_BYTES, keep=KEEP, read_only=read_only))

    def close(self) -> None:
        self._log.close()

    @property
    def closed(self) -> bool:
        return self._log.closed

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def schema_version(self) -> int:
        return SCHEMA_VERSION

    def append(self, entry: AuditEntry) -> None:
        """Write one line and flush it. Does nothing on a read-only store; refuses once closed."""
        try:
            self._log.append(entry.line())
        except LogClosedError as exc:
            msg = f"the audit log {self._log.path} is closed"
            raise ValueError(msg) from exc

    def query(
        self,
        *,
        verb: str | None = None,
        principal: str | None = None,
        result_prefix: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 100,
    ) -> list[AuditEntry]:
        """Matching entries over every retained file, newest first."""
        found: list[AuditEntry] = []
        for path in self._log.files():
            entries = list(read(path, AuditEntry.model_validate_json))
            found.extend(
                e
                for e in entries
                if (verb is None or e.verb == verb)
                and (principal is None or e.principal == principal)
                and (result_prefix is None or e.result.startswith(result_prefix))
                and (since is None or e.ts >= since)
                and (until is None or e.ts <= until)
            )
            # Lines are appended in time order: a file that starts before `since` is the
            # last one that can hold a match.
            if since is not None and entries and entries[0].ts < since:
                break
        found.sort(key=lambda e: e.ts, reverse=True)
        return found[:limit]


__all__ = ["KEEP", "ROTATE_BYTES", "SCHEMA_VERSION", "AuditEntry", "AuditStore"]
