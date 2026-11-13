"""AuditStore — the audit log as rotated JSON lines (``audit.jsonl``; ADR 0011, lean-logs).

One line per verb invocation (MCP or CLI), appended by the owner process only. Bodies and
binaries are redacted before reaching this layer. Not derived: a lost file is lost logging.

- **Codec.** :class:`AuditEntry` is the line: ``model_dump_json`` out, ``model_validate_json``
  in, fields in declaration order. ``ts`` is UTC ISO 8601 and reads back UTC-aware.
- **The file.** The shelf's ``jsonl-log``: one flushed line per entry, rotation before an
  append would pass :data:`ROTATE_BYTES` (at most :data:`KEEP` files, a line never split),
  newest file first, a missing file or a line that does not parse skipped.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self

from jsonl_log import JsonlLog, LogClosedError, read
from pydantic import BaseModel, Field, field_validator

#: 3 adds ``exposed`` and ``consent`` (entity-sensitivity D12).
SCHEMA_VERSION = 3

#: The size a file may reach before the next append rotates it: 5 MiB.
ROTATE_BYTES = 5 * 1024 * 1024

#: How many files the owner's and the agents' lines keep: ``audit.jsonl`` and ``audit.jsonl.1`` … ``.9``. At the busiest
#: day's rate of those verbs (about 740 lines an hour) that is a week.
KEEP = 10

#: The jobs' lines keep fewer, in ``audit-jobs.jsonl``: they were over 90 % of the lines and, with one shared file, pushed
#: every other verb out within a day (a2kay-9shh).
JOBS_KEEP = 3
JOBS_FILE = "audit-jobs.jsonl"
JOB_PRINCIPAL_PREFIX = "job:"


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
        return self.model_dump_json(fallback=str, exclude_none=False, exclude={"exposed", "consent"} - self._present()).encode() + b"\n"

    def _present(self) -> set[str]:
        """The sensitivity members this line carries; the others are left off the line."""
        return {name for name in ("exposed", "consent") if getattr(self, name) is not None}


class AuditStore:
    """The audit log for one instance. Append-only at the application level."""

    def __init__(self, log: JsonlLog, jobs_log: JsonlLog) -> None:
        self._log = log
        self._jobs_log = jobs_log

    @classmethod
    def open(cls, path: Path | str) -> AuditStore:
        """The log at ``path`` for the owner's and the agents' verbs, and ``audit-jobs.jsonl`` beside it for the jobs'."""
        target = Path(path)
        return cls(
            JsonlLog.open(target, rotate_bytes=ROTATE_BYTES, keep=KEEP),
            JsonlLog.open(target.with_name(JOBS_FILE), rotate_bytes=ROTATE_BYTES, keep=JOBS_KEEP),
        )

    def close(self) -> None:
        self._log.close()
        self._jobs_log.close()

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
        """Write one line and flush it; refuses once closed."""
        is_job = entry.principal is not None and entry.principal.startswith(JOB_PRINCIPAL_PREFIX)
        try:
            (self._jobs_log if is_job else self._log).append(entry.line())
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
        """Matching entries over every retained file of both logs, newest first."""
        found: list[AuditEntry] = []
        for log in (self._log, self._jobs_log):
            for path in log.files():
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
                # last one of this log that can hold a match.
                if since is not None and entries and entries[0].ts < since:
                    break
        found.sort(key=lambda e: e.ts, reverse=True)
        return found[:limit]


__all__ = ["JOBS_KEEP", "KEEP", "ROTATE_BYTES", "SCHEMA_VERSION", "AuditEntry", "AuditStore"]
