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

    @functools.wraps(read)
    def held(self: S, *args: P.args, **kwargs: P.kwargs) -> R:
        with self._snapshot():
            return read(self, *args, **kwargs)

    return held


class StoreBase:
    def __init__(self, conn: sqlite3.Connection, reader: sqlite3.Connection | None = None) -> None:
        self._conn = conn
        self._reader = reader
        self._read_lock = threading.RLock()
        self._writing = threading.local()
        self._snapshotting = False
        self._lock = threading.RLock()
        self._changed_nodes: set[str] = set()
        self._changed_keys: set[str] = set()
        self._upserted: set[str] = set()
        self._written: set[str] = set()
        self._moved: set[str] = set()
        self._bound_under: object = None
        self._derived_under: object = None
        self._contained_under: object = None
        self._asked_under: object = None
        self._level_changes: dict[str, int] = {}
        self.path: Path | None = None

    def exclusive(self) -> AbstractContextManager[object]:
        return self._lock

    @contextmanager
    def write_unit(self) -> Generator[None]:
        with self._lock:
            if getattr(self._writing, "depth", 0):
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

    def _migrate(self) -> None:
        _apply_schema(self._conn)

    def _exec(self, sql: str, params: Sequence[object] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, [bound(p) for p in params])

    def _reads_aside(self, sql: str) -> bool:
        return self._reader is not None and not getattr(self._writing, "depth", 0) and sql.lstrip()[:6].upper() == "SELECT"

    def _one[R: tuple[object, ...]](self, shape: type[R], sql: str, params: Sequence[object] = ()) -> R | None:
        del shape
        if self._reads_aside(sql):
            assert self._reader is not None  # noqa: S101
            with self._read_lock:
                return cast("R | None", self._reader.execute(sql, [bound(p) for p in params]).fetchone())
        with self._lock:
            return cast("R | None", self._exec(sql, params).fetchone())

    def _all[R: tuple[object, ...]](self, shape: type[R], sql: str, params: Sequence[object] = ()) -> list[R]:
        del shape
        if self._reads_aside(sql):
            assert self._reader is not None  # noqa: S101
            with self._read_lock:
                return cast("list[R]", self._reader.execute(sql, [bound(p) for p in params]).fetchall())
        with self._lock:
            return cast("list[R]", self._exec(sql, params).fetchall())

    @contextmanager
    def _snapshot(self) -> Generator[None]:
        if self._reader is None or getattr(self._writing, "depth", 0):
            with self._lock:
                yield
            return
        with self._read_lock:
            if self._snapshotting:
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

    @contextmanager
    def transaction(self) -> Generator[None]:
        with self._lock, transaction(self._conn):
            before: int = getattr(self._writing, "depth", 0)
            self._writing.depth = before + 1
            try:
                yield
            finally:
                self._writing.depth = before

    def connection(self) -> sqlite3.Connection:
        return self._conn
