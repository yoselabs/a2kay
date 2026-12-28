from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Self

from jsonl_log import JsonlLog, LogClosedError, read
from pydantic import BaseModel, Field, field_validator

SCHEMA_VERSION = 3

ROTATE_BYTES = 5 * 1024 * 1024

KEEP = 10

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
    args_redacted: dict[str, object]
    result: str
    latency_ms: int
    trace_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    schema_version: int = SCHEMA_VERSION
    exposed: list[dict[str, str]] | None = None
    consent: str | None = None

    @field_validator("ts", mode="after")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

    def line(self) -> bytes:
        return self.model_dump_json(fallback=str, exclude_none=False, exclude={"exposed", "consent"} - self._present()).encode() + b"\n"

    def _present(self) -> set[str]:
        return {name for name in ("exposed", "consent") if getattr(self, name) is not None}


class AuditStore:
    def __init__(self, log: JsonlLog, jobs_log: JsonlLog) -> None:
        self._log = log
        self._jobs_log = jobs_log

    @classmethod
    def open(cls, path: Path | str) -> AuditStore:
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
                if since is not None and entries and entries[0].ts < since:
                    break
        found.sort(key=lambda e: e.ts, reverse=True)
        return found[:limit]


__all__ = ["JOBS_KEEP", "KEEP", "ROTATE_BYTES", "SCHEMA_VERSION", "AuditEntry", "AuditStore"]
