"""RunHistoryStore — append-only SQLite sidecar for job run history (job-scheduler).

Replaces the process-local ``_LAST_RUN`` dict: every job run (driven by the
scheduler or by ``admin run_job``) appends one row, so ``job_status`` survives a
serve restart and the scheduler's "is this job due?" check reads a durable
``last_run_at``. Opened once per process as the single writer, append-only at the
application level (no UPDATE); the scheduler's open drops each job's oldest runs
beyond ``RUNS_KEPT_PER_JOB``.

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
from typing import TYPE_CHECKING, Self, cast

from pydantic import TypeAdapter
from sqlite_sidecar import connect, from_text_utc, to_text

#: A job's free-form result as JSON: pydantic's codec, ``str`` for what it cannot encode.
_ANY: TypeAdapter[object] = TypeAdapter(object)

if TYPE_CHECKING:
    import sqlite3
    from datetime import datetime
    from pathlib import Path

SCHEMA_VERSION = 1
#: Runs kept per job when the scheduler opens the history: a year of an hourly job is 8760, so this
#: is weeks of detail at a few KiB a row, not an archive.
RUNS_KEPT_PER_JOB = 1000
#: A store opened with ``keep`` prunes the job it just recorded for every this many inserts: a server that
#: stays up for months is bounded too, not only at start.
PRUNE_EVERY = 100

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


#: A ``job_runs`` row as selected: name, status, duration, result (JSON text or NULL), error, started, finished.
_RunTuple = tuple[str, str, int, object, str | None, str, str]


@dataclass(frozen=True)
class JobRunResult:
    """How one run of a job ended."""

    name: str
    status: str  # "success" | "failed" | "timed-out"
    duration_ms: int
    result: object = None
    error: str | None = None


@dataclass(frozen=True)
class RunRow:
    name: str
    status: str
    duration_ms: int
    result: object
    error: str | None
    started_at: datetime
    finished_at: datetime


class RunHistoryStore:
    """SQLite-backed run history. Append-only at the application level."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._keep: int | None = None
        self._since_prune = 0

    def _prune(self, name: str | None = None) -> None:
        """Drop every run but the newest ``keep`` of ``name`` (of every job when ``None``)."""
        self._conn.execute(
            """
            DELETE FROM job_runs WHERE rowid IN (
                SELECT rowid FROM (
                    SELECT rowid, row_number() OVER (PARTITION BY name ORDER BY finished_at DESC, rowid DESC) AS n
                    FROM job_runs WHERE ?1 IS NULL OR name = ?1
                ) WHERE n > ?2
            )
            """,
            [name, self._keep],
        )

    @classmethod
    def open(cls, path: Path | str, *, keep: int | None = None) -> RunHistoryStore:
        """Open the history at ``path``, creating its table.

        ``keep`` drops, per job, every run but the newest ``keep``: the scheduler (the one long-lived
        writer) passes it at start, and the store prunes a job again every ``PRUNE_EVERY`` runs it records, so a server
        that stays up for months stays bounded. The newest run
        of a job is what ``last`` and ``last_run_at`` read, so they never change."""
        store = cls(connect(path))
        try:
            for statement in _SCHEMA_SQL:
                store._conn.execute(statement)
            if keep is not None:
                store._keep = keep
                store._prune()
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
                None if result.result is None else _ANY.dump_json(result.result, fallback=str).decode(),
                result.error,
                to_text(started_at),
                to_text(finished_at),
                SCHEMA_VERSION,
            ],
        )
        self._since_prune += 1
        if self._keep is not None and self._since_prune >= PRUNE_EVERY:
            self._since_prune = 0
            self._prune(result.name)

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
        return from_text_utc(row[0]) if row and row[0] is not None else None


def _row_to_run(row: _RunTuple) -> RunRow:
    result = row[3]
    if isinstance(result, str):
        result = json.loads(result)
    return RunRow(
        name=row[0],
        status=row[1],
        duration_ms=row[2],
        result=result,
        error=row[4],
        started_at=from_text_utc(row[5]),
        finished_at=from_text_utc(row[6]),
    )


__all__ = ["PRUNE_EVERY", "RUNS_KEPT_PER_JOB", "SCHEMA_VERSION", "RunHistoryStore", "RunRow"]
