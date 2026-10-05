"""Audit and run rows move from the DuckDB files once, and the old files stay (audit-log,
job-runtime; sqlite-graph-and-logs D7). Every row here is fictional.
"""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import duckdb
import pytest

from a2kay.services.audit_store import AuditStore
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.legacy_duckdb import LegacyMigrationError

if TYPE_CHECKING:
    from pathlib import Path

T0 = datetime(2026, 9, 14, 9, 30, 15, 123000, tzinfo=UTC)

_OLD_AUDIT = """
CREATE TABLE audit_log (
    ts TIMESTAMP NOT NULL, instance TEXT NOT NULL, principal TEXT, verb TEXT NOT NULL,
    args_redacted JSON, result TEXT NOT NULL, latency_ms INTEGER, trace_id TEXT NOT NULL,
    schema_version INTEGER NOT NULL
);
ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS session_id TEXT;
"""

_OLD_RUNS = """
CREATE TABLE job_runs (
    name TEXT NOT NULL, status TEXT NOT NULL, duration_ms INTEGER NOT NULL, result JSON,
    error TEXT, started_at TIMESTAMPTZ NOT NULL, finished_at TIMESTAMPTZ NOT NULL,
    schema_version INTEGER NOT NULL
);
"""


def _old_audit(path: Path, n: int = 3) -> None:
    """An ``audit.duckdb`` as the DuckDB store wrote it: aware UTC bound into ``TIMESTAMP``."""
    conn = duckdb.connect(str(path))
    conn.execute(_OLD_AUDIT)
    for i in range(n):
        conn.execute(
            "INSERT INTO audit_log VALUES (?, 'kay-demo', ?, ?, ?, 'ok', ?, ?, 2, ?)",
            [T0 + timedelta(minutes=i), "mcp:claude-code", f"entity.read.{i}", json.dumps({"ref": f"note/{i}"}), i, f"tr-{i}", f"s-{i}"],
        )
    conn.close()


def _snapshot(*paths: Path) -> dict[str, bytes | None]:
    return {p.name: (p.read_bytes() if p.exists() else None) for p in paths}


def test_audit_rows_move_and_the_old_file_stays(tmp_path: Path) -> None:
    """audit-log "Rows move and the old file stays"."""
    legacy = tmp_path / "audit.duckdb"
    _old_audit(legacy)

    with AuditStore.open(tmp_path / "audit.sqlite", legacy=legacy) as store:
        rows = sorted(store.query(), key=lambda e: e.trace_id)

    assert [(r.verb, r.principal, r.session_id, r.args_redacted, r.result, r.latency_ms) for r in rows] == [
        (f"entity.read.{i}", "mcp:claude-code", f"s-{i}", {"ref": f"note/{i}"}, "ok", i) for i in range(3)
    ]
    assert [r.ts for r in rows] == [T0 + timedelta(minutes=i) for i in range(3)], "the same instants, UTC-aware"
    assert all(r.ts.tzinfo is UTC for r in rows)
    assert not legacy.exists()
    assert (tmp_path / "audit.duckdb.migrated").exists()


def test_a_second_open_copies_nothing(tmp_path: Path) -> None:
    legacy = tmp_path / "audit.duckdb"
    _old_audit(legacy)
    AuditStore.open(tmp_path / "audit.sqlite", legacy=legacy).close()
    with AuditStore.open(tmp_path / "audit.sqlite", legacy=legacy) as store:
        assert store.count() == 3


def test_a_copy_interrupted_before_the_rename_completes(tmp_path: Path) -> None:
    """audit-log "A copy interrupted before the rename completes"."""
    legacy = tmp_path / "audit.duckdb"
    _old_audit(legacy)
    AuditStore.open(tmp_path / "audit.sqlite", legacy=legacy).close()
    (tmp_path / "audit.duckdb.migrated").rename(legacy)  # as if the process died before the rename

    with AuditStore.open(tmp_path / "audit.sqlite", legacy=legacy) as store:
        assert store.count() == 3
    assert not legacy.exists()
    assert (tmp_path / "audit.duckdb.migrated").exists()


def test_diverged_files_refuse_and_change_nothing(tmp_path: Path) -> None:
    """audit-log "Diverged files refuse"."""
    legacy = tmp_path / "audit.duckdb"
    _old_audit(legacy, n=3)
    target = tmp_path / "audit.sqlite"
    with AuditStore.open(target) as store:  # a log that already has a different history
        assert store.count() == 0
    with AuditStore.open(target) as store:
        from a2kay.services.audit_store import AuditEntry  # noqa: PLC0415 — local to the setup

        store.append(AuditEntry(verb="entity.create", args_redacted={}, result="ok", latency_ms=1))
    before = _snapshot(legacy, target)

    with pytest.raises(LegacyMigrationError) as caught:
        AuditStore.open(target, legacy=legacy)

    assert str(legacy) in str(caught.value)
    assert str(target) in str(caught.value)
    assert _snapshot(legacy, target) == before


def test_a_file_that_is_not_duckdb_refuses_naming_it(tmp_path: Path) -> None:
    legacy = tmp_path / "audit.duckdb"
    legacy.write_text("fictional history, not a database")
    with pytest.raises(LegacyMigrationError, match=r"audit\.duckdb"):
        AuditStore.open(tmp_path / "audit.sqlite", legacy=legacy)
    assert legacy.read_text() == "fictional history, not a database"


def test_rows_left_in_a_wal_by_an_unclean_exit_migrate(tmp_path: Path) -> None:
    legacy = tmp_path / "audit.duckdb"
    _old_audit(legacy, n=1)
    crash = textwrap.dedent(
        """
        import os, sys, duckdb
        conn = duckdb.connect(sys.argv[1])
        conn.execute("PRAGMA disable_checkpoint_on_shutdown")
        conn.execute("SET wal_autocheckpoint = '1TB'")
        conn.execute("INSERT INTO audit_log VALUES (now(), 'kay-demo', 'cli', 'entity.update', '{}', 'ok', 1, 'tr-wal', 2, NULL)")
        os._exit(0)
        """
    )
    subprocess.run([sys.executable, "-c", crash, str(legacy)], check=True)
    assert (tmp_path / "audit.duckdb.wal").exists(), "the setup must leave a WAL behind"

    with AuditStore.open(tmp_path / "audit.sqlite", legacy=legacy) as store:
        assert sorted(r.trace_id for r in store.query()) == ["tr-0", "tr-wal"]
    assert not (tmp_path / "audit.duckdb.wal").exists()
    assert (tmp_path / "audit.duckdb.migrated").exists()


def test_a_version_1_log_without_session_ids_migrates(tmp_path: Path) -> None:
    legacy = tmp_path / "audit.duckdb"
    conn = duckdb.connect(str(legacy))
    conn.execute(_OLD_AUDIT.split("ALTER", maxsplit=1)[0])
    conn.execute("INSERT INTO audit_log VALUES (?, 'old', 'sess-1', 'entity.read', '{}', 'ok', 3, 'tr-1', 1)", [T0])
    conn.close()
    with AuditStore.open(tmp_path / "audit.sqlite", legacy=legacy) as store:
        assert [(r.trace_id, r.schema_version, r.session_id) for r in store.query()] == [("tr-1", 1, None)]


def test_run_history_from_the_duckdb_store_survives(tmp_path: Path) -> None:
    """job-runtime "run history from the DuckDB store survives the upgrade"."""
    legacy = tmp_path / "runs.duckdb"
    conn = duckdb.connect(str(legacy))
    conn.execute(_OLD_RUNS)
    finished = datetime(2026, 9, 14, 3, 0, tzinfo=UTC)
    conn.execute(
        "INSERT INTO job_runs VALUES ('digest', 'success', 1200, ?, NULL, ?, ?, 1)",
        [json.dumps({"notes": 4}), finished - timedelta(seconds=1.2), finished],
    )
    conn.close()

    with RunHistoryStore.open(tmp_path / "runs.sqlite", legacy=legacy) as store:
        assert store.last_run_at("digest") == finished
        row = store.last("digest")
        assert row is not None
        assert (row.status, row.duration_ms, row.result) == ("success", 1200, {"notes": 4})
    assert (tmp_path / "runs.duckdb.migrated").exists()
