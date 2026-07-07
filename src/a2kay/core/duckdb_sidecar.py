"""DuckDB sidecar connect — the shared `DuckDBSidecar` connection helper.

a2kay's derived state lives in per-concern DuckDB *sidecar* files (graph, audit,
search, job history). Each store owns a single writer connection and opens it the
same way: normalize the target, create the parent directory for a file target,
support the ``":memory:"`` passthrough, then ``duckdb.connect``. This module is
the one place that dance lives, so the stores stop repeating it (and never drift
apart on it again).

Connection acquisition only — each store keeps its own schema, migrations, and
query surface. This is deliberately *not* a lifecycle base class; see the
`dry-store-lifecycle` change design for why the rejected `derived-index` base
does not fit these four stores.
"""

from __future__ import annotations

from pathlib import Path

import duckdb


def connect(path: Path | str) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB connection for a sidecar store.

    For a file target, create the parent directory (``parents=True,
    exist_ok=True``) so a store can be opened under a not-yet-created vault
    subtree. The ``":memory:"`` target opens an in-memory connection and touches
    no filesystem path.
    """
    target = str(path)
    if target != ":memory:":
        target = str(Path(path))
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(target)


__all__ = ["connect"]
