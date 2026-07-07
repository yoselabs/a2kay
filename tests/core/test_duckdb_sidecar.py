from __future__ import annotations

from pathlib import Path

from a2kay.core import duckdb_sidecar


def test_connect_creates_missing_parent_directory(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "deeper" / "store.duckdb"
    assert not target.parent.exists()

    conn = duckdb_sidecar.connect(target)
    try:
        assert target.parent.is_dir()
        conn.execute("CREATE TABLE t (x INTEGER)")
        conn.execute("INSERT INTO t VALUES (1)")
        assert conn.execute("SELECT count(*) FROM t").fetchone()[0] == 1
    finally:
        conn.close()


def test_connect_in_memory_touches_no_filesystem(tmp_path: Path) -> None:
    conn = duckdb_sidecar.connect(":memory:")
    try:
        conn.execute("CREATE TABLE t (x INTEGER)")
        assert conn.execute("SELECT count(*) FROM t").fetchone()[0] == 0
        # nothing was written under the working tree
        assert not any(tmp_path.iterdir())
        assert not Path(":memory:").exists()
    finally:
        conn.close()


def test_connect_reopen_keeps_data(tmp_path: Path) -> None:
    target = tmp_path / "store.duckdb"
    conn = duckdb_sidecar.connect(target)
    conn.execute("CREATE TABLE t (x INTEGER)")
    conn.execute("INSERT INTO t VALUES (42)")
    conn.close()

    reopened = duckdb_sidecar.connect(target)
    try:
        assert reopened.execute("SELECT x FROM t").fetchone()[0] == 42
    finally:
        reopened.close()


def test_connect_accepts_str_path(tmp_path: Path) -> None:
    target = tmp_path / "sub" / "store.duckdb"
    conn = duckdb_sidecar.connect(str(target))
    try:
        assert target.parent.is_dir()
    finally:
        conn.close()
