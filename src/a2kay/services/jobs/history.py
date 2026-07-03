"""RunHistoryStore — append-only DuckDB sidecar for job run history (job-scheduler).

Replaces the process-local ``_LAST_RUN`` dict: every job run (driven by the
scheduler or by ``admin run_job``) appends one row, so ``job_status`` survives a
serve restart and the scheduler's "is this job due?" check reads a durable
``last_run_at``. Mirrors :class:`AuditStore` — opened once per process as the
single writer, append-only at the application level (no UPDATE/DELETE).

Schema v1::

    job_runs(
        name            TEXT,
        status          TEXT,          -- 'success' | 'failed' | 'timed-out'
        duration_ms     INTEGER,
        result          JSON,          -- the job's structured result, or NULL
        error           TEXT,
        started_at      TIMESTAMPTZ,
        finished_at     TIMESTAMPTZ,
        schema_version  INTEGER
    )
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import duckdb

from a2kay.core.json_util import json_fallback

if TYPE_CHECKING:
    from a2kay.services.jobs.runner import JobRunResult

SCHEMA_VERSION = 1

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS job_runs (
    name            TEXT NOT NULL,
    status          TEXT NOT NULL,
    duration_ms     INTEGER NOT NULL,
    result          JSON,
    error           TEXT,
    started_at      TIMESTAMPTZ NOT NULL,
    finished_at     TIMESTAMPTZ NOT NULL,
    schema_version  INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS job_runs_by_name ON job_runs(name);
CREATE INDEX IF NOT EXISTS job_runs_by_finished ON job_runs(finished_at);
"""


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
    """DuckDB-backed run history. Append-only at the application level."""

    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self._conn = conn

    @classmethod
    def open(cls, path: Path | str) -> RunHistoryStore:
        target = ":memory:" if str(path) == ":memory:" else str(Path(path))
        if target != ":memory:":
            Path(target).parent.mkdir(parents=True, exist_ok=True)
        conn = duckdb.connect(target)
        store = cls(conn)
        store._conn.execute(_SCHEMA_SQL)
        return store

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> RunHistoryStore:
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
                started_at,
                finished_at,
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
        row = self._conn.execute("SELECT max(finished_at) FROM job_runs WHERE name = ?", [name]).fetchone()
        return row[0] if row and row[0] is not None else None


def _row_to_run(row: tuple) -> RunRow:
    result = row[3]
    if isinstance(result, str):
        result = json.loads(result)
    return RunRow(
        name=row[0],
        status=row[1],
        duration_ms=int(row[2]),
        result=result,
        error=row[4],
        started_at=row[5],
        finished_at=row[6],
    )


__all__ = ["SCHEMA_VERSION", "RunHistoryStore", "RunRow"]
