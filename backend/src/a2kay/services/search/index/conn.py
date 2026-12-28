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

    LevelSource = Callable[[Sequence[str]], dict[str, int]]


def connect(target: str) -> sqlite3.Connection:
    try:
        return sqlite_sidecar.connect(target, extensions={"sqlite_vec": sqlite_vec.load})
    except sqlite_sidecar.ExtensionUnavailableError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "sqlite_vec"}) from exc


@dataclass(frozen=True)
class Reader:
    """A read connection and the lock held for one statement and its fetch; ``close`` takes it to wait for the statement."""

    conn: sqlite3.Connection
    lock: AbstractContextManager[object]
    thread: threading.Thread | None = None


def vec_bytes(vector: Sequence[float]) -> bytes:
    return sqlite_vec.serialize_float32(list(vector))


def json_list(values: Collection[object]) -> str:
    return json.dumps(list(values))


def as_int(value: object) -> int:
    if isinstance(value, int):
        return value
    msg = f"expected an integer column, got {value!r}"
    raise TypeError(msg)


def as_float(value: object) -> float:
    if isinstance(value, int | float):
        return float(value)
    msg = f"expected a numeric column, got {value!r}"
    raise TypeError(msg)


def as_str(value: object) -> str:
    if isinstance(value, str):
        return value
    msg = f"expected a text column, got {value!r}"
    raise TypeError(msg)


def as_text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def as_blob(value: object) -> bytes | None:
    return value if isinstance(value, bytes) else None


class SearchConnection:
    def __init__(self, conn: sqlite3.Connection, writer: sqlite3.Connection | None = None, cache: EmbeddingCache | None = None) -> None:
        self._conn = conn
        self._writer = writer or conn
        self.cache = cache
        self._wlock = threading.RLock()
        self._stem_lock = threading.Lock()
        self._rlock = threading.RLock()
        self._local = threading.local()
        self._readers: list[Reader] = []
        self._readers_lock = threading.Lock()
        self._closed = False
        self.path: Path | None = None
        if not self._table_exists("search_meta"):
            self._writer.execute("CREATE TABLE IF NOT EXISTS search_meta(key TEXT PRIMARY KEY, value TEXT)")
        self._conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp.search_vocab USING fts5vocab(main, search_fts, row)")
        self._stemmer: Tokens | None = None
        self.levels: LevelSource | None = None
        self.skip_kinds: frozenset[str] = frozenset()
        self.progress: Callable[[int, int], None] | None = None

    def close(self) -> None:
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
                if self._closed:
                    reader.conn.close()
                    msg = "Cannot operate on a closed database."
                    raise sqlite3.ProgrammingError(msg)
                self._readers.append(reader)
            self._local.reader = reader
        return reader

    def _drop_dead_readers(self) -> None:
        with self._readers_lock:
            gone = [r for r in self._readers if r.thread is not None and not r.thread.is_alive()]
            self._readers = [r for r in self._readers if r not in gone]
        for reader in gone:
            with reader.lock:
                reader.conn.close()

    def open_readers(self) -> int:
        with self._readers_lock:
            return len(self._readers)

    def _open_reader(self) -> Reader:
        assert self.path is not None  # noqa: S101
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
