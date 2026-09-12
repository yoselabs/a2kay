"""Owner-conflict classification (serve-single-owner: refuse a second owner cleanly).

Two levels:
- fast unit tests over the classifier with synthetic exceptions (both spec scenarios);
- one real integration test where a *second process* holds the DuckDB write lock, so
  the genuine ``duckdb.IOException`` is translated to ``OwnerConflictError``.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import duckdb
import pytest

from a2kay.core.owner_lock import is_owner_conflict, open_stores_or_conflict
from a2kay.core.typed_errors import OwnerConflictError

_LOCK_MSG = 'IO Error: Could not set lock on file "/x/graph.duckdb": Conflicting lock is held in /usr/bin/python (PID 123) by user x.'


def test_is_owner_conflict_true_on_lock_signature() -> None:
    assert is_owner_conflict(duckdb.IOException(_LOCK_MSG)) is True


def test_is_owner_conflict_false_on_other_io_error() -> None:
    assert is_owner_conflict(duckdb.IOException("IO Error: No such file or directory")) is False


def test_is_owner_conflict_false_on_non_duckdb_error() -> None:
    assert is_owner_conflict(ValueError("nope")) is False


def test_open_stores_or_conflict_translates_lock_error() -> None:
    def opener() -> None:
        raise duckdb.IOException(_LOCK_MSG)

    with pytest.raises(OwnerConflictError) as ei:
        open_stores_or_conflict(opener, vault=Path("/vault"))
    err = ei.value
    assert err.details["reason"] == "owner_conflict"
    assert err.details["vault"] == "/vault"
    # The original DuckDB error is chained, not swallowed.
    assert isinstance(err.__cause__, duckdb.IOException)


def test_open_stores_or_conflict_passes_through_unrelated_failure() -> None:
    """Spec scenario: an unrelated startup failure keeps its own real error."""

    def opener() -> None:
        msg = "IO Error: file is corrupt"
        raise duckdb.IOException(msg)

    with pytest.raises(duckdb.IOException) as ei:
        open_stores_or_conflict(opener, vault=Path("/vault"))
    assert not isinstance(ei.value, OwnerConflictError)


def test_open_stores_or_conflict_returns_value_on_success() -> None:
    assert open_stores_or_conflict(lambda: 42, vault=Path("/vault")) == 42


def test_real_second_process_lock_is_classified(tmp_path: Path) -> None:
    """A genuine cross-process DuckDB lock conflict maps to OwnerConflictError."""
    db = tmp_path / "graph.duckdb"
    holder_src = textwrap.dedent(
        f"""
        import duckdb, sys
        con = duckdb.connect({str(db)!r})
        con.execute("CREATE TABLE t(x int)")
        print("READY", flush=True)
        sys.stdin.readline()  # hold the lock until the test releases us
        """
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", holder_src],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline().strip() == "READY"  # lock is held now

        with pytest.raises(OwnerConflictError):
            open_stores_or_conflict(lambda: duckdb.connect(str(db)), vault=tmp_path)
    finally:
        assert holder.stdin is not None
        holder.stdin.write("\n")
        holder.stdin.flush()
        holder.wait(timeout=10)
