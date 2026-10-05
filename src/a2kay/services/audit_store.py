"""AuditStore — append-only SQLite sidecar for the audit log (``audit.sqlite``).

Per ADR 0011 and the audit-log spec, one row per verb invocation (MCP or CLI).
Bodies and binaries are redacted before reaching this layer; the store only
INSERTs and SELECTs. Application code never UPDATEs or DELETEs rows. Not derived:
a corrupt file is reported, never set aside. The first open copies the rows of the
previous ``audit.duckdb`` (``legacy_duckdb``).

Schema v2 (v1 lacked ``session_id``; its rows stay readable with a null session id):
    audit_log(
        ts               TEXT,          -- UTC, fixed-width ISO (sqlite_sidecar.to_text)
        instance         TEXT,
        principal        TEXT,          -- 'mcp:<client>' | 'job:<name>' | 'cli' (v1: session id)
        session_id       TEXT,          -- the MCP session id, when the call had one
        verb             TEXT,
        args_redacted    TEXT,          -- JSON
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
from typing import TYPE_CHECKING, Any, Self, cast

from a2kay.core.json_util import json_fallback
from a2kay.services.legacy_duckdb import adopt, as_utc
from a2kay.services.sqlite_sidecar import connect, from_text, to_text

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

SCHEMA_VERSION = 2

_SCHEMA_SQL = (
    """CREATE TABLE IF NOT EXISTS audit_log (
    ts              TEXT NOT NULL,
    instance        TEXT NOT NULL,
    principal       TEXT,
    verb            TEXT NOT NULL,
    args_redacted   TEXT,
    result          TEXT NOT NULL,
    latency_ms      INTEGER,
    trace_id        TEXT NOT NULL,
    schema_version  INTEGER NOT NULL,
    session_id      TEXT
)""",
    "CREATE INDEX IF NOT EXISTS audit_by_ts ON audit_log(ts)",
    "CREATE INDEX IF NOT EXISTS audit_by_verb ON audit_log(verb)",
)

#: The columns, in the order an INSERT names them — and the order the DuckDB rows are read.
_COLUMNS = ("ts", "instance", "principal", "session_id", "verb", "args_redacted", "result", "latency_ms", "trace_id", "schema_version")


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
    """SQLite-backed audit log. Append-only at application level."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    @classmethod
    def open(cls, path: Path | str, *, legacy: Path | None = None) -> AuditStore:
        """Open the log at ``path``; ``legacy`` names the previous ``audit.duckdb``, whose
        rows the first open copies before renaming it ``*.migrated``."""
        store = cls(connect(path))
        try:
            store._migrate()
            if legacy is not None:
                adopt(store._conn, legacy, table="audit_log", columns=_COLUMNS, decode=_from_duckdb, target=path)
        except BaseException:
            store.close()
            raise
        return store

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _migrate(self) -> None:
        for statement in _SCHEMA_SQL:
            self._conn.execute(statement)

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
                to_text(entry.ts),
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
        # Fixed-width UTC text on both sides, so text order is time order.
        if since is not None:
            clauses.append("ts >= ?")
            params.append(to_text(since))
        if until is not None:
            clauses.append("ts <= ?")
            params.append(to_text(until))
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
        row = cast("tuple[int] | None", self._conn.execute("SELECT count(*) FROM audit_log").fetchone())
        return row[0] if row else 0


def _row_to_entry(row: tuple[Any, ...]) -> AuditEntry:
    args = row[4]
    if isinstance(args, str):
        args = json.loads(args)
    return AuditEntry(
        ts=from_text(row[0], aware=True),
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


def _from_duckdb(row: dict[str, Any]) -> list[object]:
    """One ``audit.duckdb`` row as this store writes it. DuckDB's ``TIMESTAMP`` held the
    aware UTC stamp as naive local time; JSON came back as text."""
    ts = as_utc(row["ts"], naive_is_local=True)
    args = row["args_redacted"]
    return [
        to_text(ts) if ts is not None else None,
        row["instance"],
        row["principal"],
        row["session_id"],
        row["verb"],
        args if isinstance(args, str) or args is None else json.dumps(args, default=json_fallback),
        row["result"],
        row["latency_ms"],
        row["trace_id"],
        row["schema_version"],
    ]


__all__ = ["SCHEMA_VERSION", "AuditEntry", "AuditStore"]
