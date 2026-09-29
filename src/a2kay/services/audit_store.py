"""AuditStore — append-only DuckDB sidecar for the audit log.

Per ADR 0011 and the audit-log spec, one row per verb invocation (MCP or CLI).
Bodies and binaries are redacted before reaching this layer; the store only
INSERTs and SELECTs. Application code never UPDATEs or DELETEs rows.

Schema v2 (v1 lacked ``session_id``; its rows stay readable with a null session id):
    audit_log(
        ts               TIMESTAMP,
        instance         TEXT,
        principal        TEXT,          -- 'mcp:<client>' | 'job:<name>' | 'cli' (v1: session id)
        session_id       TEXT,          -- the MCP session id, when the call had one
        verb             TEXT,
        args_redacted    JSON,
        result           TEXT,          -- 'ok' | 'warn:<reason>' | 'error:<reason>'
        latency_ms       INTEGER,
        trace_id         TEXT,
        schema_version   INTEGER
    )
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Self

from duckdb_sidecar import connect

from a2kay.core.json_util import json_fallback

if TYPE_CHECKING:
    from pathlib import Path

    import duckdb

SCHEMA_VERSION = 2

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS audit_log (
    ts              TIMESTAMP NOT NULL,
    instance        TEXT NOT NULL,
    principal       TEXT,
    verb            TEXT NOT NULL,
    args_redacted   JSON,
    result          TEXT NOT NULL,
    latency_ms      INTEGER,
    trace_id        TEXT NOT NULL,
    schema_version  INTEGER NOT NULL
);

ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS session_id TEXT;

CREATE INDEX IF NOT EXISTS audit_by_ts ON audit_log(ts);
CREATE INDEX IF NOT EXISTS audit_by_verb ON audit_log(verb);
"""


@dataclass
class AuditEntry:
    verb: str
    args_redacted: dict[str, Any]  # captured verb kwargs (wire envelope) — A2K-NO-DICT-STR-ANY disabled by design
    result: str  # 'ok' | 'warn:<reason>' | 'error:<reason>'
    latency_ms: int
    instance: str = "default"
    principal: str | None = None
    session_id: str | None = None
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    ts: datetime = field(default_factory=lambda: datetime.now(UTC))
    schema_version: int = SCHEMA_VERSION


class AuditStore:
    """DuckDB-backed audit log. Append-only at application level."""

    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self._conn = conn

    @classmethod
    def open(cls, path: Path | str) -> AuditStore:
        store = cls(connect(path))
        store._migrate()
        return store

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _migrate(self) -> None:
        self._conn.execute(_SCHEMA_SQL)

    @property
    def schema_version(self) -> int:
        return SCHEMA_VERSION

    def append(self, entry: AuditEntry) -> None:
        """Insert one row. The only writer path the application exposes."""
        self._conn.execute(
            """
            INSERT INTO audit_log
                (ts, instance, principal, session_id, verb, args_redacted, result,
                 latency_ms, trace_id, schema_version)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                entry.ts,
                entry.instance,
                entry.principal,
                entry.session_id,
                entry.verb,
                json.dumps(entry.args_redacted, default=json_fallback),
                entry.result,
                entry.latency_ms,
                entry.trace_id,
                entry.schema_version,
            ],
        )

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
        """Read audit rows. Exposed via AdminRouter (CLI-only by default)."""
        clauses: list[str] = []
        params: list[Any] = []
        if verb is not None:
            clauses.append("verb = ?")
            params.append(verb)
        if principal is not None:
            clauses.append("principal = ?")
            params.append(principal)
        if result_prefix is not None:
            clauses.append("result LIKE ?")
            params.append(f"{result_prefix}%")
        if since is not None:
            clauses.append("ts >= ?")
            params.append(since)
        if until is not None:
            clauses.append("ts <= ?")
            params.append(until)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        # strings above and every VALUE is a `?` bind — nothing here is caller text.
        sql = f"""
            SELECT ts, instance, principal, verb, args_redacted, result,
                   latency_ms, trace_id, schema_version, session_id
            FROM audit_log
            {where}
            ORDER BY ts DESC
            LIMIT ?
        """  # noqa: S608
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [_row_to_entry(r) for r in rows]

    def count(self) -> int:
        row = self._conn.execute("SELECT count(*) FROM audit_log").fetchone()
        return int(row[0]) if row else 0


def _row_to_entry(row: tuple[Any, ...]) -> AuditEntry:
    args = row[4]
    if isinstance(args, str):
        args = json.loads(args)
    return AuditEntry(
        ts=row[0],
        instance=row[1],
        principal=row[2],
        verb=row[3],
        args_redacted=args or {},
        result=row[5],
        latency_ms=int(row[6]) if row[6] is not None else 0,
        trace_id=row[7],
        schema_version=int(row[8]),
        session_id=row[9],
    )


__all__ = ["SCHEMA_VERSION", "AuditEntry", "AuditStore"]
