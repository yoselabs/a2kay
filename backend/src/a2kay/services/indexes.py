from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import batched
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from async_scope import to_thread_joined
from sqlite_sidecar import is_corruption

from a2kay.core.sliced import run_sliced
from a2kay.core.typed_errors import DerivedStoreDamagedError
from a2kay.core.vault.vault_paths import is_indexable
from a2kay.services.derived_store import mark_for_rebuild
from a2kay.services.graph.indexer import IndexStats, finish_full_walk, index_vault
from a2kay.vaultfiles.walk import VaultReader, iter_indexable

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Generator, Mapping, Sequence

    from a2kay.core.schema import EntityType
    from a2kay.core.writes.write_guard import WriteGuard
    from a2kay.services.graph.store import GraphStore


_GRAPH_BATCH = 10
_BATCH = 25
_REINDEX_SLICE = 0.1


def _indexable_file(vault: Path, rel: str) -> bool:
    return (vault / rel).is_file() and is_indexable(Path(rel))


async def _listing(vault: Path) -> list[str]:
    rels: list[str] = []
    await run_sliced(iter_indexable(vault), lambda path: rels.append(path.relative_to(vault).as_posix()))
    return rels


@contextmanager
def _rebuilt_on_drift(name: str, path: Path | None) -> Generator[None]:
    try:
        yield
    except sqlite3.DatabaseError as exc:
        if not is_corruption(exc):
            raise
        mark_for_rebuild(path)
        msg = f"index_drift: the {name} index is damaged; restart a2kay and it is rebuilt from the vault"
        raise DerivedStoreDamagedError(
            msg,
            hint="restart a2kay (the write you made is saved in the vault)",
            details={"store": name},
            cause=exc,
        ) from exc


class SchemaSource(Protocol):
    @property
    def schemas(self) -> dict[str, EntityType]: ...


@dataclass(frozen=True)
class Walk:
    """One model's part in a rebuild: its share of every batch of files, then its end of the pass.

    ``batch`` is called for each batch of the listing under the write guard, with the reader the other
    models of the pass read through; ``finish`` runs after the last batch and takes the guard itself.
    """

    batch: Callable[[Sequence[str], VaultReader], None]
    finish: Callable[[WriteGuard], Awaitable[None]]


class Index(Protocol):
    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = (), reader: VaultReader | None = None) -> None: ...

    def walk(self, listing: Sequence[str]) -> Walk: ...

    def ensure(self) -> None: ...


class GraphIndex:
    def __init__(self, vault: Path, ontology: SchemaSource, store: GraphStore) -> None:
        self._vault = vault
        self._ontology = ontology
        self._store = store

    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = (), reader: VaultReader | None = None) -> None:
        with self._store.write_unit():
            self._apply(changed=changed, removed=removed, reader=reader)

    def _apply(self, *, changed: Sequence[str], removed: Sequence[str], reader: VaultReader | None) -> None:
        self._store.delete_file_stamps(removed)
        for node in self._store.nodes_at_paths(removed):
            self._store.delete_edges_from(node.uri)
            self._store.delete_derived_from(node.uri)
            self._store.delete_node(node.uri)
        with _rebuilt_on_drift("graph", self._store.path):
            index_vault(self._vault, self._ontology.schemas, self._store, changed_only=True, paths=[*changed, *removed], reader=reader)

    def walk(self, listing: Sequence[str]) -> Walk:  # noqa: ARG002
        schemas = self._ontology.schemas
        stats: list[IndexStats] = []

        def batch(files: Sequence[str], reader: VaultReader) -> None:
            for part in batched(files, _GRAPH_BATCH):
                with _rebuilt_on_drift("graph", self._store.path):
                    stats.append(index_vault(self._vault, schemas, self._store, paths=part, reader=reader))

        async def finish(guard: WriteGuard) -> None:
            async with guard:
                with _rebuilt_on_drift("graph", self._store.path):
                    finish_full_walk(self._vault, schemas, self._store, stats)

        return Walk(batch, finish)

    def ensure(self) -> None:
        pass


class SearchWriter(Protocol):
    def is_built(self) -> bool: ...
    def build(self, vault: Path, schemas: dict[str, EntityType]) -> object: ...
    def embed_pending(self) -> int: ...
    def update_files(self, vault: Path, rels: Sequence[str], schemas: dict[str, EntityType], reader: VaultReader | None = None) -> None: ...
    def forget_files(self, is_gone: Callable[[str], bool]) -> None: ...
    def mark_rebuilt(self) -> None: ...
    def remove_files(self, rels: Sequence[str]) -> None: ...
    def restamp(self, levels: Mapping[str, int]) -> None: ...


class SearchIndex:
    def __init__(self, vault: Path, ontology: SchemaSource, store: SearchWriter) -> None:
        self._vault = vault
        self._ontology = ontology
        self._store = store

    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = (), reader: VaultReader | None = None) -> None:
        with _rebuilt_on_drift("search", getattr(self._store, "path", None)):
            self._store.remove_files(removed)
            self._store.update_files(self._vault, changed, self._ontology.schemas, reader)

    def walk(self, listing: Sequence[str]) -> Walk:
        schemas = self._ontology.schemas
        path = getattr(self._store, "path", None)
        built = self._store.is_built()

        def batch(files: Sequence[str], reader: VaultReader) -> None:
            if built:
                with _rebuilt_on_drift("search", path):
                    self._store.update_files(self._vault, files, schemas, reader)

        async def finish(guard: WriteGuard) -> None:
            async with guard:
                with _rebuilt_on_drift("search", path):
                    if not built:
                        _ = await to_thread_joined(lambda: self._store.build(self._vault, schemas))
                        return
                    listed = set(listing)
                    self._store.forget_files(lambda rel: rel not in listed and not _indexable_file(self._vault, rel))
                    self._store.mark_rebuilt()

        return Walk(batch, finish)

    def ensure(self) -> None:
        with _rebuilt_on_drift("search", getattr(self._store, "path", None)):
            if not self._store.is_built():
                self._store.build(self._vault, self._ontology.schemas)


class LevelSync:
    def __init__(self, graph: GraphStore, search: SearchWriter) -> None:
        self._graph = graph
        self._search = search

    def _sync(self) -> None:
        with _rebuilt_on_drift("search", getattr(self._search, "path", None)):
            moved = self._graph.take_level_changes()
            self._search.restamp(self._graph.levels(list(moved)) if moved else {})

    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = (), reader: VaultReader | None = None) -> None:  # noqa: ARG002
        self._sync()

    def walk(self, listing: Sequence[str]) -> Walk:  # noqa: ARG002
        async def finish(guard: WriteGuard) -> None:
            async with guard:
                self._sync()

        return Walk(lambda files, reader: None, finish)  # noqa: ARG005

    def ensure(self) -> None:
        self._sync()


class IndexSet:
    def __init__(self, vault: Path, *indexes: Index) -> None:
        self._vault = vault
        self._indexes = indexes

    @classmethod
    def of(cls, vault: Path, ontology: SchemaSource, graph: GraphStore, search: SearchWriter | None) -> IndexSet:
        indexes: list[Index] = [GraphIndex(vault, ontology, graph)]
        if search is not None:
            indexes.append(SearchIndex(vault, ontology, search))
            indexes.append(LevelSync(graph, search))
        return cls(vault, *indexes)

    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = (), reader: VaultReader | None = None) -> None:
        reader = VaultReader(self._vault) if reader is None else reader
        for index in self._indexes:
            index.apply(changed=changed, removed=removed, reader=reader)

    async def rebuild(self, guard: WriteGuard) -> None:
        listing = await _listing(self._vault)
        walks = [index.walk(listing) for index in self._indexes]

        def batch(files: tuple[str, ...]) -> None:
            reader = VaultReader(self._vault)
            for walk in walks:
                walk.batch(files, reader)

        await run_sliced(batched(listing, _BATCH), batch, hold=lambda: guard, budget=_REINDEX_SLICE)
        for walk in walks:
            await walk.finish(guard)

    def ensure(self) -> None:
        for index in self._indexes:
            index.ensure()


__all__ = ["GraphIndex", "Index", "IndexSet", "LevelSync", "SchemaSource", "SearchIndex", "Walk"]
