"""Owner-conflict classification (serve-single-owner: refuse a second owner cleanly).

Two levels:
- fast unit tests over the translation, driving it with synthetic exceptions;
- one real integration test where a *second process* holds the DuckDB write lock, so
  the genuine ``duckdb.IOException`` is translated to ``OwnerConflictError``.

Whether a given exception *is* the lock conflict is `duckdb_sidecar.is_lock_conflict`
and is tested there, against a second interpreter rather than a hand-built exception.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import duckdb
import pytest

from a2kay.core.owner_lock import open_stores_or_conflict
from a2kay.core.typed_errors import OwnerConflictError

_LOCK_MSG = 'IO Error: Could not set lock on file "/x/graph.duckdb": Conflicting lock is held in /usr/bin/python (PID 123) by user x.'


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
