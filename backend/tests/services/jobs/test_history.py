from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from a2kay.core.calls.call_context import Call, entered
from a2kay.services.jobs.history import PRUNE_EVERY, JobErrorLog, JobRunResult, RunHistoryStore

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("reset", ["success", "partial", "failed", "skipped"])
def test_network_streak_uses_run_status_and_deterministic_order(tmp_path: Path, reset: str) -> None:
    at = datetime(2026, 12, 30, 11, 37, 59, tzinfo=UTC)
    with RunHistoryStore.open(tmp_path / "runs.sqlite") as store:
        for minute in (0, 1):
            started = at + timedelta(minutes=minute)
            store.record(JobRunResult("demo", "failed", 1, result={"network_outage": True}), started_at=started, finished_at=started)
        assert store.network_since("demo") == at
        assert store.network_since("other") is None
        status = "success" if reset == "partial" else reset
        store.record(
            JobRunResult("demo", status, 1, result={"failed": 1} if reset == "partial" else None),
            started_at=at + timedelta(minutes=1),
            finished_at=at + timedelta(minutes=1),
        )
        assert store.network_since("demo") == (at if reset == "skipped" else None)


@pytest.mark.parametrize("stamped", [False, True])
def test_job_wire_logs_keep_the_full_exception_only_in_local_history(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, stamped: bool
) -> None:
    path = tmp_path / "runs.sqlite"
    logger = JobErrorLog(logging.getLogger("test.job.wire"), path)
    failure = RuntimeError("Zephyr confidential task project/zephyr")
    if stamped:
        failure.__dict__["a2kay_job"] = "demo"
    with entered(Call(principal="job:demo" if not stamped else "cli")):
        logger.error("internal_error trace_id=%s", "Zephyr confidential task", exc_info=failure)
    assert "Zephyr" not in caplog.text
    assert "project/zephyr" not in caplog.text
    with RunHistoryStore.open(path) as store:
        assert "Zephyr confidential task" in store.wire_errors("demo")[0]
        assert store.wire_errors("other") == []


def test_failure_diagnostics_are_durable_before_a_run_finishes(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    with RunHistoryStore.open(path) as store:
        store.record_failure("demo", {"message": "Zephyr confidential task", "details": {"ref": "project/zephyr"}})
        with RunHistoryStore.open(path) as reader:
            assert "Zephyr confidential task" in reader.wire_errors("demo")[0]
            assert reader.last("demo") is None


def _result(
    name: str = "demo",
    status: str = "success",
    duration_ms: int = 12,
    result: object = None,
    error: str | None = None,
) -> JobRunResult:
    return JobRunResult(name=name, status=status, duration_ms=duration_ms, result=result, error=error)


def test_record_then_last_roundtrips(tmp_path: Path) -> None:
    store = RunHistoryStore.open(tmp_path / "runs.sqlite")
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


def test_opening_with_keep_drops_all_but_the_newest_runs_of_each_job(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    store = RunHistoryStore.open(path)
    t0 = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    for minute in range(5):
        at = t0 + timedelta(minutes=minute)
        store.record(_result(name="busy", error=f"run {minute}"), started_at=at, finished_at=at)
    store.record(_result(name="rare"), started_at=t0, finished_at=t0)
    store.close()

    def rows(name: str) -> int:
        with closing(sqlite3.connect(path)) as raw:
            return int(raw.execute("SELECT count(*) FROM job_runs WHERE name = ?", [name]).fetchone()[0])

    with RunHistoryStore.open(path) as untouched:
        assert untouched.last("busy") is not None
    assert rows("busy") == 5

    with RunHistoryStore.open(path, keep=2) as pruned:
        last = pruned.last("busy")
        assert last is not None
        assert last.error == "run 4"
        assert pruned.last_run_at("busy") == t0 + timedelta(minutes=4)
    assert (rows("busy"), rows("rare")) == (2, 1)


def test_a_long_running_store_prunes_a_job_as_it_records_not_only_at_open(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    t0 = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    with RunHistoryStore.open(path, keep=3) as store:
        for n in range(PRUNE_EVERY - 1):
            at = t0 + timedelta(seconds=n)
            store.record(_result(name="busy", error=f"run {n}"), started_at=at, finished_at=at)
        with closing(sqlite3.connect(path)) as raw:
            assert raw.execute("SELECT count(*) FROM job_runs").fetchone()[0] == PRUNE_EVERY - 1
        at = t0 + timedelta(seconds=PRUNE_EVERY)
        store.record(_result(name="busy", error="newest"), started_at=at, finished_at=at)
        with closing(sqlite3.connect(path)) as raw:
            assert raw.execute("SELECT count(*) FROM job_runs").fetchone()[0] == 3
        last = store.last("busy")
        assert last is not None
        assert last.error == "newest"


def test_last_returns_the_most_recent_row(tmp_path: Path) -> None:
    store = RunHistoryStore.open(tmp_path / "runs.sqlite")
    t0 = datetime(2026, 6, 28, 9, 0, tzinfo=UTC)
    store.record(_result(status="failed", error="boom"), started_at=t0, finished_at=t0)
    t1 = t0 + timedelta(minutes=5)
    store.record(_result(status="success"), started_at=t1, finished_at=t1)

    row = store.last("demo")
    assert row is not None
    assert row.status == "success"
    assert store.last_run_at("demo") == t1
    store.close()


def test_full_run_clock_survives_restart_and_ignores_reactive_runs(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    at = datetime(2026, 6, 28, tzinfo=UTC)
    with RunHistoryStore.open(path, keep=1) as store:
        store.record(_result(), started_at=at, finished_at=at)
        for minute in range(1, PRUNE_EVERY + 1):
            store.record(_result(), started_at=at, finished_at=at + timedelta(minutes=minute), full_run=False)
    with RunHistoryStore.open(path, keep=1) as store:
        assert store.last_full_run_at("demo") == at


def test_old_sidecar_rows_migrate_as_full_runs(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE job_runs (name TEXT, status TEXT, duration_ms INTEGER, result TEXT, error TEXT, "
            "started_at TEXT, finished_at TEXT, schema_version INTEGER)"
        )
        conn.execute(
            "INSERT INTO job_runs VALUES ('demo', 'success', 1, NULL, NULL, '2026-06-28 00:00:00.000000', '2026-06-28 00:00:00.000000', 1)"
        )
    with RunHistoryStore.open(path) as store:
        assert store.last_full_run_at("demo") == datetime(2026, 6, 28, tzinfo=UTC)
