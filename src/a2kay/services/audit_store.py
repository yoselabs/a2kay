"""AuditStore — the audit log as rotated JSON lines (``audit.jsonl``; ADR 0011, lean-logs).

One line per verb invocation (MCP or CLI), appended by the owner process only. Bodies and
binaries are redacted before reaching this layer. Not derived: a lost file is lost logging.

- **Codec.** :class:`AuditEntry` is the line: ``model_dump_json`` out, ``model_validate_json``
  in, fields in declaration order. ``ts`` is UTC ISO 8601 and reads back UTC-aware.
- **Rotation.** Before an append would take ``audit.jsonl`` past :data:`ROTATE_BYTES`, the
  files shift — ``.3`` → ``.4`` (the oldest is dropped), …, ``audit.jsonl`` → ``.1`` — so at
  most :data:`KEEP` files exist. A line is never split across files.
- **Writes.** One ``write`` + ``flush`` per entry, no ``fsync``. The size is counted in
  process, seeded by one ``stat`` at open.
- **Reads.** Newest file first; a missing file or a line that does not parse is skipped.
  A ``read_only`` store (a CLI reader beside the owner) reads and never appends.
"""

from __future__ import annotations

import contextlib
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self

from pydantic import BaseModel, Field, ValidationError, field_validator

from a2kay.core.json_util import json_fallback

if TYPE_CHECKING:
    from collections.abc import Iterator
    from io import BufferedWriter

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

    def __init__(self, path: Path, *, read_only: bool = False) -> None:
        self._path = path
        self._read_only = read_only
        self._file: BufferedWriter | None = None
        self._size = 0
        self._closed = False

    @classmethod
    def open(cls, path: Path | str, *, read_only: bool = False) -> AuditStore:
        """The log at ``path``. ``read_only`` (a reader beside the owner) never appends."""
        store = cls(Path(path), read_only=read_only)
        if not read_only:
            _ = store._open_current()
        return store

    def close(self) -> None:
        self._close_file()
        self._closed = True

    @property
    def closed(self) -> bool:
        return self._closed

    def _close_file(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def schema_version(self) -> int:
        return SCHEMA_VERSION

    def append(self, entry: AuditEntry) -> None:
        """Write one line and flush it. Does nothing on a read-only store; refuses once closed."""
        if self._closed:
            msg = f"the audit log {self._path} is closed"
            raise ValueError(msg)
        if self._read_only:
            return
        data = entry.line()
        if self._size and self._size + len(data) > ROTATE_BYTES:
            self._rotate()
        file = self._file or self._open_current()
        file.write(data)
        file.flush()
        self._size += len(data)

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
        for path in self._files():
            entries = list(_read(path))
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

    def _files(self) -> list[Path]:
        return [self._path, *(self._rotated(n) for n in range(1, KEEP))]

    def _rotated(self, n: int) -> Path:
        return self._path.with_name(f"{self._path.name}.{n}")

    def _open_current(self) -> BufferedWriter:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self._path.open("ab")
        self._size = self._file.tell()
        return self._file

    def _rotate(self) -> None:
        self._close_file()
        for n in range(KEEP - 1, 1, -1):
            with contextlib.suppress(FileNotFoundError):
                self._rotated(n - 1).replace(self._rotated(n))
        with contextlib.suppress(FileNotFoundError):
            self._path.replace(self._rotated(1))
        self._size = 0


def _read(path: Path) -> Iterator[AuditEntry]:
    """Every entry in one file; a missing file or a line that does not parse is skipped."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return
    for line in raw.splitlines():
        if not line.strip():
            continue
        with contextlib.suppress(ValidationError):
            yield AuditEntry.model_validate_json(line)


__all__ = ["KEEP", "ROTATE_BYTES", "SCHEMA_VERSION", "AuditEntry", "AuditStore"]
