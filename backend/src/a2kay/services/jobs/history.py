from __future__ import annotations

import json
import logging
import sqlite3
import traceback
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, cast, override

from pydantic import TypeAdapter
from sqlite_sidecar import connect, from_text_utc, to_text, transaction

from a2kay.core.calls.call_context import current_call
from a2kay.services.jobs.outages import network_run

_ANY: TypeAdapter[object] = TypeAdapter(object)

if TYPE_CHECKING:
    from datetime import datetime
    from pathlib import Path

SCHEMA_VERSION = 3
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
    "CREATE TABLE IF NOT EXISTS job_wire_errors (name TEXT NOT NULL, error TEXT NOT NULL)",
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
            ORDER BY finished_at DESC, rowid DESC
            LIMIT 1
            """,
            [name],
        ).fetchone()
        return _row_to_run(row) if row else None

    def network_since(self, name: str) -> datetime | None:
        rows = self._conn.execute(
            "SELECT status, result, started_at FROM job_runs WHERE name = ? ORDER BY finished_at DESC, rowid DESC", (name,)
        )
        since = None
        for status, result, at in rows:
            if status == "skipped":
                continue
            if status != "failed" or not network_run(json.loads(result) if result else None):
                break
            started = from_text_utc(at)
            since = min(since, started) if since is not None else started
        return since

    def record_wire_error(self, name: str, error: str) -> None:
        self._conn.execute("INSERT INTO job_wire_errors (name, error) VALUES (?, ?)", (name, error))
        self._conn.execute(
            "DELETE FROM job_wire_errors WHERE name = ? AND rowid NOT IN "
            "(SELECT rowid FROM job_wire_errors WHERE name = ? ORDER BY rowid DESC LIMIT ?)",
            (name, name, RUNS_KEPT_PER_JOB),
        )

    def record_failure(self, name: str, diagnostic: dict[str, object]) -> None:
        self.record_wire_error(name, _ANY.dump_json(diagnostic, fallback=str).decode())

    def wire_errors(self, name: str) -> list[str]:
        rows = self._conn.execute("SELECT error FROM job_wire_errors WHERE name = ? ORDER BY rowid DESC LIMIT 20", (name,)).fetchall()
        return [row[0] for row in rows]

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


class JobErrorLog(logging.Logger):
    def __init__(self, logger: logging.Logger, path: Path) -> None:
        super().__init__(logger.name, logger.level)
        self._logger = logger
        self._path = path

    @override
    def isEnabledFor(self, level: int) -> bool:
        return self._logger.isEnabledFor(level)

    @override
    def handle(self, record: logging.LogRecord) -> None:
        failure = record.exc_info[1] if isinstance(record.exc_info, tuple) else None
        job = getattr(failure, "a2kay_job", None)
        call = current_call()
        if not isinstance(job, str) and call is not None and call.principal.startswith("job:"):
            job = call.principal.removeprefix("job:")
        if isinstance(job, str):
            diagnostic = record.getMessage()
            if failure is not None:
                diagnostic += "\n" + "".join(traceback.format_exception(failure))
            record.msg = "job_failed; the owner should inspect local job history with `a2kay admin job_status --name <job>`"
            record.args = ()
            record.exc_info = None
            record.exc_text = None
            record.stack_info = None
            try:
                with RunHistoryStore.open(self._path) as store:
                    store.record_wire_error(job, diagnostic)
            except (OSError, sqlite3.Error):
                self._logger.log(logging.ERROR, "job diagnostics could not be retained; the owner should inspect local job history storage")
        self._logger.handle(record)


__all__ = ["PRUNE_EVERY", "RUNS_KEPT_PER_JOB", "SCHEMA_VERSION", "JobErrorLog", "RunHistoryStore", "RunRow"]
