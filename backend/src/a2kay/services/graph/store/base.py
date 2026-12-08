"""The connection a graph store holds: its locks, its transactions, and how a statement runs on it."""

from __future__ import annotations

import functools
import threading
from contextlib import contextmanager
from typing import TYPE_CHECKING, Concatenate, Self, cast

from sqlite_sidecar import transaction

from a2kay.services.graph.store.sql import bound
from a2kay.services.graph.store_schema import migrate as _apply_schema

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable, Generator, Sequence
    from contextlib import AbstractContextManager
    from pathlib import Path


def whole[S: StoreBase, **P, R](read: Callable[Concatenate[S, P], R]) -> Callable[Concatenate[S, P], R]:
    """A read of several statements, held whole: a write on the loop cannot land between them (a2kay-6x01.48)."""

    @functools.wraps(read)
    def held(self: S, *args: P.args, **kwargs: P.kwargs) -> R:
        with self._snapshot():
            return read(self, *args, **kwargs)

    return held


class StoreBase:
    """One SQLite connection with the locks around it, the state a pass keeps between its steps, and how a statement runs.

    Writes go through one connection under one lock, one at a time. A file store has a second,
    read-only connection for reads: in WAL mode a reader never waits for the writer, so a
    page's reads no longer queue behind an index pass or a long check (the owner UI waited
    26-38 s for reads that take milliseconds). A memory store has one connection for both.
    """

    def __init__(self, conn: sqlite3.Connection, reader: sqlite3.Connection | None = None) -> None:
        self._conn = conn
        # The read-only connection (a file store), its own lock, and whether this thread is inside a write
        # transaction: it reads through the writer then, so it sees what it has not yet committed.
        self._reader = reader
        self._read_lock = threading.RLock()
        self._writing = threading.local()
        self._snapshotting = False
        # A find reads in a worker thread while a write runs on the loop (a2kay-6x01.48): a statement, with
        # its rows fetched, and a whole transaction each hold this, so a read never sees half of a write.
        # Re-entrant: a transaction nests, and a read runs inside one.
        self._lock = threading.RLock()
        # Nodes whose keys changed since the last bind, and every key they gained or
        # lost. Unbound in one statement at the start of `bind_all_pending` rather than
        # one per node: an index pass upserts every node it walks, and a statement per
        # node scanned the edge table that many times (a full index of a 1,900-note
        # vault went from 30 s to 84 s). Nothing reads bindings between the walk and the
        # bind that follows it.
        self._changed_nodes: set[str] = set()
        self._changed_keys: set[str] = set()
        # What the next bind and derive may have to look at beyond those: the nodes upserted,
        # the sources whose references were written or unbound, and the nodes whose
        # container may have changed. Cost scales with the change, not the graph
        # (a2kay-1mdi). A step's first run in a process, and a run under other inputs than
        # its last (the ontology moved), look at everything.
        self._upserted: set[str] = set()
        self._written: set[str] = set()
        self._moved: set[str] = set()
        self._bound_under: object = None
        self._derived_under: object = None
        self._contained_under: object = None
        self._asked_under: object = None
        # Effective levels that moved since the search index last took them (D4).
        self._level_changes: dict[str, int] = {}
        #: The file this store lives in; ``None`` in memory. What a damaged store is
        #: marked by (``derived_store``).
        self.path: Path | None = None

    def exclusive(self) -> AbstractContextManager[object]:
        """Held for a write of several statements, so a read in a worker thread sees the graph before it or after it."""
        return self._lock

    @contextmanager
    def write_unit(self) -> Generator[None]:
        """Several writes seen whole by a reader: it sees the graph before them or after them, never between.

        Unlike :meth:`transaction` it commits what was done when the block raises: an index pass that fails midway
        leaves its writes in place and what it still owes in memory, for the next pass to finish.
        """
        with self._lock:
            if getattr(self._writing, "depth", 0):  # inside a transaction: the outer unit decides
                yield
                return
            self._conn.execute("BEGIN IMMEDIATE")
            self._writing.depth = 1
            try:
                yield
            finally:
                self._writing.depth = 0
                if self._conn.in_transaction:
                    self._conn.execute("COMMIT")

    def close(self) -> None:
        with self._lock:
            if self._reader is not None:
                with self._read_lock:
                    self._reader.close()
            self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # --- migrations --------------------------------------------------------

    def _migrate(self) -> None:
        """Create the schema, or empty a file of another version (``graph.store_schema``)."""
        _apply_schema(self._conn)

    def _exec(self, sql: str, params: Sequence[object] = ()) -> sqlite3.Cursor:
        """Run ``sql`` with every ``datetime`` parameter in the file's text form."""
        with self._lock:
            return self._conn.execute(sql, [bound(p) for p in params])

    def _reads_aside(self, sql: str) -> bool:
        """Whether this statement may run on the read-only connection: a plain ``SELECT``, from a thread that is not
        inside a write transaction (that one reads its own unsaved writes through the writer)."""
        return self._reader is not None and not getattr(self._writing, "depth", 0) and sql.lstrip()[:6].upper() == "SELECT"

    def _one[R: tuple[object, ...]](self, shape: type[R], sql: str, params: Sequence[object] = ()) -> R | None:
        """The first row of ``sql``, which the caller knows to be a ``shape`` (the SELECT's columns, in order)."""
        del shape  # read by the type checker only
        if self._reads_aside(sql):
            assert self._reader is not None  # noqa: S101 — narrows what `_reads_aside` checked
            with self._read_lock:
                return cast("R | None", self._reader.execute(sql, [bound(p) for p in params]).fetchone())
        with self._lock:
            return cast("R | None", self._exec(sql, params).fetchone())

    def _all[R: tuple[object, ...]](self, shape: type[R], sql: str, params: Sequence[object] = ()) -> list[R]:
        """Every row of ``sql``, which the caller knows to be a ``shape`` (the SELECT's columns, in order)."""
        del shape  # read by the type checker only
        if self._reads_aside(sql):
            assert self._reader is not None  # noqa: S101 — narrows what `_reads_aside` checked
            with self._read_lock:
                return cast("list[R]", self._reader.execute(sql, [bound(p) for p in params]).fetchall())
        with self._lock:
            return cast("list[R]", self._exec(sql, params).fetchall())

    @contextmanager
    def _snapshot(self) -> Generator[None]:
        """Several reads as one: one snapshot of the file on the read connection (a write cannot land between them),
        or the write lock on a memory store and inside a write transaction (a2kay-6x01.48)."""
        if self._reader is None or getattr(self._writing, "depth", 0):
            with self._lock:
                yield
            return
        with self._read_lock:
            if self._snapshotting:  # a whole read inside a whole read: the outer one's snapshot holds
                yield
                return
            self._reader.execute("BEGIN")
            self._snapshotting = True
            try:
                yield
            finally:
                self._snapshotting = False
                self._reader.execute("COMMIT")

    @property
    def schema_version(self) -> int:
        row = self._one(tuple[int], "SELECT schema_version FROM schema_meta")
        return row[0] if row else 0

    # --- transaction context ----------------------------------------------

    @contextmanager
    def transaction(self) -> Generator[None]:
        """One unit, committed whole or not at all; nests as a savepoint inside another."""
        with self._lock, transaction(self._conn):
            before: int = getattr(self._writing, "depth", 0)
            self._writing.depth = before + 1
            try:
                yield
            finally:
                self._writing.depth = before

    def connection(self) -> sqlite3.Connection:
        """The graph database's connection, for a feature that keeps its own SQL.

        Evidence verification and schema suggestions query the graph's tables and, for
        proposals, keep one table of their own in the same file. That SQL belongs to the
        feature, not here — this store holds graph primitives and imports no feature. The
        connection is shared, so a feature's reads see this store's writes.
        """
        return self._conn
