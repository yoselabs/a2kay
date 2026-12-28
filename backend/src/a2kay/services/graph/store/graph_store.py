from __future__ import annotations

from pathlib import Path

from sqlite_sidecar import connect, connect_read_only

from a2kay.services.graph.store.binding import BindingStore
from a2kay.services.graph.store.dashboard import DashboardStore
from a2kay.services.graph.store.derive import DerivationStore
from a2kay.services.graph.store.paging import PagingStore


class GraphStore(BindingStore, PagingStore, DerivationStore, DashboardStore):
    @classmethod
    def open(cls, path: Path | str) -> GraphStore:
        conn = connect(path)
        conn.create_function("py_lower", 1, str.lower, deterministic=True)
        store = cls(conn)
        store.path = None if str(path) == ":memory:" else Path(path)
        store._migrate()
        if store.path is not None:
            store._reader = connect_read_only(store.path)
            store._reader.create_function("py_lower", 1, str.lower, deterministic=True)
        return store
