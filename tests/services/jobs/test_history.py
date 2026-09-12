"""RunHistoryStore — durable single-writer run history (job-scheduler).

One append-only row per job run, replacing the process-local ``_LAST_RUN`` dict.
The store is the single source of truth for both ``job_status`` and the
scheduler's "is this job due?" check, so it must survive a serve restart.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.runner import JobRunResult

if TYPE_CHECKING:
    from pathlib import Path


def _result(
    name: str = "demo",
    status: str = "success",
    duration_ms: int = 12,
    result: object = None,
    error: str | None = None,
) -> JobRunResult:
    return JobRunResult(name=name, status=status, duration_ms=duration_ms, result=result, error=error)


def test_record_then_last_roundtrips(tmp_path: Path) -> None:
    store = RunHistoryStore.open(tmp_path / "runs.duckdb")
    started = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    finished = started + timedelta(milliseconds=12)
    store.record(_result(result={"uri": "kay://project/7"}), started_at=started, finished_at=finished)

    row = store.last("demo")
    assert row is not None
    assert row.name == "demo"
    assert row.status == "success"
    assert row.duration_ms == 12
    assert row.result == {"uri": "kay://project/7"}
    assert row.error is None
    assert row.started_at == started
    assert row.finished_at == finished
    store.close()


def test_last_returns_the_most_recent_row(tmp_path: Path) -> None:
    store = RunHistoryStore.open(tmp_path / "runs.duckdb")
    t0 = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    store.record(_result(status="failed", error="boom"), started_at=t0, finished_at=t0)
    t1 = t0 + timedelta(minutes=5)
    store.record(_result(status="success"), started_at=t1, finished_at=t1)

    row = store.last("demo")
    assert row is not None
    assert row.status == "success"
    assert store.last_run_at("demo") == t1
    store.close()


def test_unknown_job_returns_none(tmp_path: Path) -> None:
    store = RunHistoryStore.open(tmp_path / "runs.duckdb")
    assert store.last("never-run") is None
    assert store.last_run_at("never-run") is None
    store.close()


def test_rows_survive_a_reopen(tmp_path: Path) -> None:
    path = tmp_path / "runs.duckdb"
    t0 = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    store = RunHistoryStore.open(path)
    store.record(_result(), started_at=t0, finished_at=t0)
    store.close()

    # A second handle over the same file (a fresh serve process) sees the row.
    reopened = RunHistoryStore.open(path)
    row = reopened.last("demo")
    assert row is not None
    assert row.status == "success"
    assert reopened.last_run_at("demo") == t0
    reopened.close()
