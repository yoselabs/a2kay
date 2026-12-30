from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, cast

from pydantic import TypeAdapter
from sqlite_sidecar import connect, from_text_utc, to_text, transaction

_ANY: TypeAdapter[object] = TypeAdapter(object)

if TYPE_CHECKING:
    import sqlite3
    from datetime import datetime
    from pathlib import Path

SCHEMA_VERSION = 2
RUNS_KEPT_PER_JOB = 1000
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
    full_run        INTEGER NOT NULL DEFAULT 1,
    schema_version  INTEGER NOT NULL
)""",
    "CREATE INDEX IF NOT EXISTS job_runs_by_name ON job_runs(name)",
    "CREATE INDEX IF NOT EXISTS job_runs_by_finished ON job_runs(finished_at)",
)


_RunTuple = tuple[str, str, int, object, str | None, str, str]


@dataclass(frozen=True)
class JobRunResult:
    """How one run of a job ended."""

    name: str
    status: str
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
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._keep: int | None = None
        self._since_prune = 0

    def _prune(self, name: str | None = None) -> None:
        self._conn.execute(
            """
            DELETE FROM job_runs WHERE rowid IN (
                SELECT rowid FROM (
                    SELECT rowid, row_number() OVER (PARTITION BY name ORDER BY finished_at DESC, rowid DESC) AS n
                    FROM job_runs WHERE ?1 IS NULL OR name = ?1
                ) WHERE n > ?2 AND rowid NOT IN (SELECT max(rowid) FROM job_runs WHERE full_run = 1 GROUP BY name)
            )
            """,
            [name, self._keep],
        )

    @classmethod
    def open(cls, path: Path | str, *, keep: int | None = None) -> RunHistoryStore:
        store = cls(connect(path))
        try:
            for statement in _SCHEMA_SQL:
                store._conn.execute(statement)
            store._ensure_scope_column()
            if keep is not None:
                store._keep = keep
                store._prune()
        except BaseException:
            store.close()
            raise
        return store

    def _ensure_scope_column(self) -> None:
        with transaction(self._conn):
            columns = {row[1] for row in self._conn.execute("PRAGMA table_info(job_runs)")}
            if "full_run" not in columns:
                self._conn.execute("ALTER TABLE job_runs ADD COLUMN full_run INTEGER NOT NULL DEFAULT 1")

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def schema_version(self) -> int:
        return SCHEMA_VERSION

    def record(self, result: JobRunResult, *, started_at: datetime, finished_at: datetime, full_run: bool = True) -> None:
        self._conn.execute(
            """
            INSERT INTO job_runs
                (name, status, duration_ms, result, error,
                 started_at, finished_at, schema_version, full_run)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                int(full_run),
            ],
        )
        self._since_prune += 1
        if self._keep is not None and self._since_prune >= PRUNE_EVERY:
            self._since_prune = 0
            self._prune(result.name)

    def last(self, name: str) -> RunRow | None:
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
        row = cast(
            "tuple[str | None] | None", self._conn.execute("SELECT max(finished_at) FROM job_runs WHERE name = ?", [name]).fetchone()
        )
        return from_text_utc(row[0]) if row and row[0] is not None else None

    def last_full_run_at(self, name: str) -> datetime | None:
        row = self._conn.execute("SELECT max(finished_at) FROM job_runs WHERE name = ? AND full_run = 1", [name]).fetchone()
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
