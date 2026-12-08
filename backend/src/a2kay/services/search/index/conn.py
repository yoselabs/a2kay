"""The connections of the search index: one writer, and a reader per thread that reads.

Split from :mod:`a2kay.services.search.index`. :class:`SearchConnection` owns the SQLite side (opening, closing, the
per-thread readers and the write transaction) and nothing of what the index means; the read paths, the embedding
store and the build are the classes that extend it.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING

import sqlite_sidecar
import sqlite_vec

from a2kay.core.typed_errors import SearchAssetMissingError

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Sequence
    from contextlib import AbstractContextManager
    from pathlib import Path

    from anyembed import EmbeddingCache

    from a2kay.services.search.match import Tokens

    #: The graph's effective rank of each uri it holds (``GraphStore.levels``).
    LevelSource = Callable[[Sequence[str]], dict[str, int]]


def connect(target: str) -> sqlite3.Connection:
    """Autocommit (transactions are explicit), WAL, and sqlite-vec loaded."""
    try:
        return sqlite_sidecar.connect(target, extensions={"sqlite_vec": sqlite_vec.load})
    except sqlite_sidecar.ExtensionUnavailableError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "sqlite_vec"}) from exc


@dataclass(frozen=True)
class Reader:
    """A read connection and the lock held for one statement and its fetch; ``close`` takes it to wait for the statement."""

    conn: sqlite3.Connection
    lock: AbstractContextManager[object]
    #: The thread that reads through it; once that thread is gone nothing can, and the connection is closed.
    thread: threading.Thread | None = None


def vec_bytes(vector: Sequence[float]) -> bytes:
    """A vector as the float32 blob ``emb`` stores and ``vec_distance_cosine`` reads."""
    return sqlite_vec.serialize_float32(list(vector))


def json_list(values: Collection[object]) -> str:
    """``values`` as the JSON array ``json_each`` unpacks in an ``IN (SELECT value FROM json_each(?))``."""
    return json.dumps(list(values))


def as_int(value: object) -> int:
    """A column read as the ``int`` the schema declares for it."""
    if isinstance(value, int):
        return value
    msg = f"expected an integer column, got {value!r}"
    raise TypeError(msg)


def as_float(value: object) -> float:
    """A column read as the ``float`` the schema declares for it (SQLite hands back an ``int`` for a whole REAL it was given)."""
    if isinstance(value, int | float):
        return float(value)
    msg = f"expected a numeric column, got {value!r}"
    raise TypeError(msg)


def as_str(value: object) -> str:
    """A column read as the ``str`` the schema declares for it."""
    if isinstance(value, str):
        return value
    msg = f"expected a text column, got {value!r}"
    raise TypeError(msg)


def as_text(value: object) -> str | None:
    """A nullable TEXT column: its text, or ``None`` for NULL."""
    return value if isinstance(value, str) else None


def as_blob(value: object) -> bytes | None:
    """A nullable BLOB column: its bytes, or ``None`` for NULL."""
    return value if isinstance(value, bytes) else None


class SearchConnection:
    """Owns search.sqlite's connections: a writer connection and a reader connection per reading thread."""

    def __init__(self, conn: sqlite3.Connection, writer: sqlite3.Connection | None = None, cache: EmbeddingCache | None = None) -> None:
        #: The reader. Every read path runs here; under WAL it never waits for the writer.
        self._conn = conn
        self._writer = writer or conn
        #: Vectors by (model, text), kept across rebuilds; ``None`` for an in-memory index.
        self.cache = cache
        self._wlock = threading.RLock()
        self._stem_lock = threading.Lock()
        self._rlock = threading.RLock()
        #: A reader connection per thread, and all of them, for closing (see `_reader`).
        self._local = threading.local()
        self._readers: list[Reader] = []
        self._readers_lock = threading.Lock()
        self._closed = False
        #: The file this store lives in; ``None`` in memory (``derived_store``).
        self.path: Path | None = None
        # Asked before created: a second process opening the file while a build holds the
        # write lock must not wait for it just to learn the table is there.
        if not self._table_exists("search_meta"):
            self._writer.execute("CREATE TABLE IF NOT EXISTS search_meta(key TEXT PRIMARY KEY, value TEXT)")
        # Document counts per stem, for the capped any-word query. A temp table: on this
        # connection only, and creating it takes no lock on the index file.
        self._conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp.search_vocab USING fts5vocab(main, search_fts, row)")
        #: The index tokenizer, porter included, run over a query's terms: the stem each is
        #: filed under, which `fts5vocab` counts (D6). Made on the first long query.
        self._stemmer: Tokens | None = None
        #: Where a chunk's sensitivity comes from: the graph, set at composition. Without
        #: one (a test's bare index) only the file's own mark and its kind's default count.
        self.levels: LevelSource | None = None
        #: Kinds the owner chose never to embed (lexical only), set at composition from the vault's config: their
        #: chunks are not pending and do not hold ``semantic`` at ``partial``.
        self.skip_kinds: frozenset[str] = frozenset()
        #: Told ``(done, total)`` files as a build walks the vault: serve's readiness stage
        #: (ADR 0066), set at composition. Called from the building thread.
        self.progress: Callable[[int, int], None] | None = None

    def close(self) -> None:
        """Waits for a read in a worker thread to finish its statement, then closes: closing a connection under a
        running statement crashes the process (a2kay-6x01.38). A read begun after this raises, it does not crash."""
        with self._wlock:
            self._closed = True
            if self.cache is not None:
                self.cache.close()
            if self._stemmer is not None:
                self._stemmer.close()
            if self._writer is not self._conn:
                self._writer.close()
            with self._readers_lock:
                readers = list(self._readers)
            for reader in readers:
                with reader.lock:
                    reader.conn.close()
            with self._rlock:
                self._conn.close()

    def _reader(self) -> Reader:
        """The connection this thread reads through (a2kay-6x01.48).

        Finds read in worker threads, and two statements interleaved on one connection hand one query another's
        rows, so a thread reads through a connection of its own: reads run side by side (SQLite releases the GIL
        in a step), and the loop, which reads once per write, never waits for a worker's long scan. An index with
        no file (in memory, or built over a bare connection) has one connection for reads and writes alike,
        guarded by the write lock."""
        if self.path is None or self._writer is self._conn:
            return Reader(self._conn, self._wlock if self._writer is self._conn else self._rlock)
        reader: Reader | None = getattr(self._local, "reader", None)
        if reader is None:
            if self._closed:
                msg = "Cannot operate on a closed database."
                raise sqlite3.ProgrammingError(msg)
            reader = self._open_reader()
            self._drop_dead_readers()
            with self._readers_lock:
                if self._closed:  # closed while this connection was opening
                    reader.conn.close()
                    msg = "Cannot operate on a closed database."
                    raise sqlite3.ProgrammingError(msg)
                self._readers.append(reader)
            self._local.reader = reader
        return reader

    def _drop_dead_readers(self) -> None:
        """Closes the connection of every reader whose thread has ended: each ``asyncio.run`` has worker threads of
        its own, and a long-lived store would otherwise keep one open connection (and its file descriptors) per run."""
        with self._readers_lock:
            gone = [r for r in self._readers if r.thread is not None and not r.thread.is_alive()]
            self._readers = [r for r in self._readers if r not in gone]
        for reader in gone:
            with reader.lock:
                reader.conn.close()

    def open_readers(self) -> int:
        """How many per-thread reader connections are open now."""
        with self._readers_lock:
            return len(self._readers)

    def _open_reader(self) -> Reader:
        assert self.path is not None  # noqa: S101 — `_reader` checked
        conn = connect(str(self.path))
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp.search_vocab USING fts5vocab(main, search_fts, row)")
        return Reader(conn, threading.RLock(), threading.current_thread())

    def _rows(self, sql: str, params: Sequence[object] = ()) -> list[tuple[object, ...]]:
        reader = self._reader()
        with reader.lock:
            return reader.conn.execute(sql, params).fetchall()

    def _row(self, sql: str, params: Sequence[object] = ()) -> tuple[object, ...] | None:
        reader = self._reader()
        with reader.lock:
            row: tuple[object, ...] | None = reader.conn.execute(sql, params).fetchone()
            return row

    def _write(self) -> AbstractContextManager[sqlite3.Connection]:
        return sqlite_sidecar.transaction(self._writer, lock=self._wlock)

    def _count(self, sql: str, params: Sequence[object] = ()) -> int:
        row = self._row(sql, params)
        return as_int(row[0]) if row is not None else 0

    def _table_exists(self, name: str = "search_chunks") -> bool:
        row = self._row("SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = ?", [name])
        return bool(row and row[0])
