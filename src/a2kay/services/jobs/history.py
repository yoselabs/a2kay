"""RunHistoryStore — append-only SQLite sidecar for job run history (job-scheduler).

Replaces the process-local ``_LAST_RUN`` dict: every job run (driven by the
scheduler or by ``admin run_job``) appends one row, so ``job_status`` survives a
serve restart and the scheduler's "is this job due?" check reads a durable
``last_run_at``. Mirrors :class:`AuditStore` — opened once per process as the
single writer, append-only at the application level (no UPDATE/DELETE). The first
open copies the rows of the previous ``runs.duckdb`` (``legacy_duckdb``).

Schema v1::

    job_runs(
        name            TEXT,
        status          TEXT,          -- 'success' | 'failed' | 'timed-out'
        duration_ms     INTEGER,
        result          TEXT,          -- JSON: the job's structured result, or NULL
        error           TEXT,
        started_at      TEXT,          -- UTC, fixed-width ISO (sqlite_sidecar.to_text)
        finished_at     TEXT,
        schema_version  INTEGER
    )
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Self, cast

from a2kay.core.json_util import json_fallback
from a2kay.services.legacy_duckdb import adopt, as_utc
from a2kay.services.sqlite_sidecar import connect, from_text, to_text

if TYPE_CHECKING:
    import sqlite3
    from datetime import datetime
    from pathlib import Path

    from a2kay.services.jobs.runner import JobRunResult

SCHEMA_VERSION = 1

_SCHEMA_SQL = (
    """CREATE TABLE IF NOT EXISTS job_runs (
    name            TEXT NOT NULL,
    status          TEXT NOT NULL,
    duration_ms     INTEGER NOT NULL,
    result          TEXT,
    error           TEXT,
    started_at      TEXT NOT NULL,
    finished_at     TEXT NOT NULL,
    schema_version  INTEGER NOT NULL
)""",
    "CREATE INDEX IF NOT EXISTS job_runs_by_name ON job_runs(name)",
    "CREATE INDEX IF NOT EXISTS job_runs_by_finished ON job_runs(finished_at)",
)

_COLUMNS = ("name", "status", "duration_ms", "result", "error", "started_at", "finished_at", "schema_version")


@dataclass(frozen=True)
class RunRow:
    name: str
    status: str
    duration_ms: int
    result: Any
    error: str | None
    started_at: datetime
    finished_at: datetime


class RunHistoryStore:
    """SQLite-backed run history. Append-only at the application level."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    @classmethod
    def open(cls, path: Path | str, *, legacy: Path | None = None) -> RunHistoryStore:
        """Open the history at ``path``; ``legacy`` names the previous ``runs.duckdb``,
        whose rows the first open copies before renaming it ``*.migrated``."""
        store = cls(connect(path))
        try:
            for statement in _SCHEMA_SQL:
                store._conn.execute(statement)
            if legacy is not None:
                adopt(store._conn, legacy, table="job_runs", columns=_COLUMNS, decode=_from_duckdb, target=path)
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

    @property
    def schema_version(self) -> int:
        return SCHEMA_VERSION

    def record(self, result: JobRunResult, *, started_at: datetime, finished_at: datetime) -> None:
        """Append one row for a completed run. The only writer path exposed."""
        self._conn.execute(
            """
            INSERT INTO job_runs
                (name, status, duration_ms, result, error,
                 started_at, finished_at, schema_version)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                result.name,
                result.status,
                result.duration_ms,
                None if result.result is None else json.dumps(result.result, default=json_fallback),
                result.error,
                to_text(started_at),
                to_text(finished_at),
                SCHEMA_VERSION,
            ],
        )

    def last(self, name: str) -> RunRow | None:
        """The most recent run for ``name``, or None if it has never run."""
        row = self._conn.execute(
            """
            SELECT name, status, duration_ms, result, error, started_at, finished_at
            FROM job_runs
            WHERE name = ?
            ORDER BY finished_at DESC
            LIMIT 1
            """,
            [name],
        ).fetchone()
        return _row_to_run(row) if row else None

    def last_run_at(self, name: str) -> datetime | None:
        """The latest finish time for ``name`` (the scheduler's due check), or None."""
        # Fixed-width UTC text: the greatest text is the latest time.
        row = cast(
            "tuple[str | None] | None", self._conn.execute("SELECT max(finished_at) FROM job_runs WHERE name = ?", [name]).fetchone()
        )
        return from_text(row[0], aware=True) if row and row[0] is not None else None


def _row_to_run(row: tuple[Any, ...]) -> RunRow:
    result = row[3]
    if isinstance(result, str):
        result = json.loads(result)
    return RunRow(
        name=row[0],
        status=row[1],
        duration_ms=int(row[2]),
        result=result,
        error=row[4],
        started_at=from_text(row[5], aware=True),
        finished_at=from_text(row[6], aware=True),
    )


def _from_duckdb(row: dict[str, Any]) -> list[object]:
    """One ``runs.duckdb`` row as this store writes it (``TIMESTAMPTZ`` came back aware)."""
    started, finished = as_utc(row["started_at"], naive_is_local=False), as_utc(row["finished_at"], naive_is_local=False)
    result = row["result"]
    return [
        row["name"],
        row["status"],
        row["duration_ms"],
        result if isinstance(result, str) or result is None else json.dumps(result, default=json_fallback),
        row["error"],
        to_text(started) if started is not None else None,
        to_text(finished) if finished is not None else None,
        row["schema_version"],
    ]


__all__ = ["SCHEMA_VERSION", "RunHistoryStore", "RunRow"]
