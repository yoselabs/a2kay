"""The vault's derived read models, behind one surface.

The vault is the source of truth; the graph and the search sidecars are read
models derived from it. Keeping a derived model current is the same job twice, so
this declares it once — :class:`Index` — and fans one call out to every registered
model.

It exists because the two were refreshed independently and neither call site
refreshed both:

- ``reconcile`` re-derived the graph and never touched search. The fs-watcher
  drives ``reconcile`` on every debounced out-of-band edit, so an Obsidian or
  ``git pull`` edit left the search chunks and embeddings stale indefinitely.
- The inverse: the attachment writer refreshed search and not the graph — while the
  projection queue is a *node column* ``GraphStore.pending()`` reads, so the
  projection backstop went blind until the next full reindex.
- Pruning a deleted file's node lived only in ``reconcile``, so ``entity.delete``
  removed the file and left the node: ``query``, ``backlinks`` and ``resolve`` kept
  answering with a deleted entity until someone reconciled.

Four verbs also hand-paired the two calls, and the two that must not refresh each
carried a docstring explaining the absent call instead of simply not making one.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from itertools import batched
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from async_scope import to_thread_joined
from sqlite_sidecar import is_corruption

from a2kay.core.sliced import run_sliced
from a2kay.core.typed_errors import DerivedStoreDamagedError
from a2kay.core.vault_paths import is_indexable
from a2kay.services.derived_store import mark_for_rebuild
from a2kay.services.files.walk import iter_indexable
from a2kay.services.graph_indexer import IndexStats, finish_full_walk, index_vault

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping, Sequence

    from a2kay.core.schema import EntityType
    from a2kay.core.write_guard import WriteGuard
    from a2kay.services.graph_store import GraphStore


#: Files per call into the indexers during a reindex, and how long a slice holds the write guard. A slice
#: is several batches, so the guard is taken once per slice and not once per batch.
_GRAPH_BATCH = 10
_SEARCH_BATCH = 25
_REINDEX_SLICE = 0.1


def _indexable_file(vault: Path, rel: str) -> bool:
    return (vault / rel).is_file() and is_indexable(Path(rel))


async def _listing(vault: Path) -> list[str]:
    """Every indexable file, vault-relative; the walk of a large tree is itself seconds, so it is sliced too."""
    rels: list[str] = []
    await run_sliced(iter_indexable(vault), lambda path: rels.append(path.relative_to(vault).as_posix()))
    return rels


@contextmanager
def _rebuilt_on_drift(name: str, path: Path | None) -> Generator[None]:
    """Turn a damaged index into a marked store and a typed "restart" error.

    Damage is SQLite corruption — a corrupt database or a file that is not one; never a
    busy or locked database, which waits rather than rebuilds. A corrupt file is not
    repaired in place, so nothing more is done in this process; the file write that came
    before is already safe in the vault.
    """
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
    """Whatever can answer "what are the types, right now?".

    An index holds one of these rather than a ``dict`` of schemas because the
    ontology is live-editable at runtime: a snapshot taken when the index was
    constructed would keep deriving against types the user has since changed.
    ``OntologyStore`` is the real one.
    """

    @property
    def schemas(self) -> dict[str, EntityType]: ...


class Index(Protocol):
    """One read model derived from the vault.

    ``changed`` and ``removed`` are vault-relative paths, and they are a COMPLETE
    statement of what moved — not a hint. A model may re-derive more, never less, and
    anything it cannot scope stays whole-graph. A caller that does not know what
    changed calls :meth:`rebuild` instead.
    """

    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = ()) -> None:
        """Bring this model up to date after those paths changed."""
        ...

    async def rebuild(self, guard: WriteGuard) -> None:
        """Re-derive this model from the whole vault, a slice at a time.

        The rebuild is cut into slices that take ``guard`` for the slice only (see
        :mod:`a2kay.core.sliced`), so a write waits for one slice and never for the whole walk.
        A slice reads what it derives from at that moment: a write that lands between two slices
        is either seen by the next or already applied by its own incremental pass.
        """
        ...

    def ensure(self) -> None:
        """Build this model only if it has never been built — the cold path a read may take.

        Cheaper than :meth:`rebuild` and narrower: a model something else keeps current
        does nothing here, so a read verb never re-derives it.
        """
        ...


class GraphIndex:
    """The entity graph, derived from the vault's frontmatter and links."""

    def __init__(self, vault: Path, ontology: SchemaSource, store: GraphStore) -> None:
        self._vault = vault
        self._ontology = ontology
        self._store = store

    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = ()) -> None:
        self._store.delete_file_stamps(removed)
        for node in self._store.nodes_at_paths(removed):
            self._store.delete_edges_from(node.uri)
            # Reified statement nodes are fileless and derived (reify-statements D7):
            # once the owner's file is gone no indexing pass can reach them, so the
            # delete path must prune them explicitly or they orphan.
            self._store.delete_derived_from(node.uri)
            self._store.delete_node(node.uri)
        # Scoped to what the caller touched: `changed` and `removed` are a COMPLETE
        # statement of what moved, so re-walking the vault to rediscover it was
        # O(vault) disk reads and frontmatter parses per O(1) edit. Every caller can
        # make that statement — a verb knows the file it just wrote, and `reconcile`
        # scans for divergence before calling. A caller that cannot must rebuild.
        #
        # Safe only because binding no longer rides the walk: `index_vault` resolves
        # every pending row and every unbound containment across the WHOLE graph after
        # it, so an entity that is not walked still gains the inbound links and the
        # parent that the walked one now satisfies.
        #
        # `changed_only` still applies on top: an entity byte-identical to what is
        # indexed keeps its node AND its edges and is skipped even when named.
        with _rebuilt_on_drift("graph", self._store.path):
            index_vault(self._vault, self._ontology.schemas, self._store, changed_only=True, paths=[*changed, *removed])

    async def rebuild(self, guard: WriteGuard) -> None:
        """The same graph a walk of the whole vault leaves, made of batches of files (see :func:`finish_full_walk`).

        A batch is a few files indexed whole, edges included; binding waits until every batch is in,
        because a link can point at a file of a later batch.
        """
        schemas = self._ontology.schemas
        rels = await _listing(self._vault)
        stats: list[IndexStats] = []

        def batch(files: tuple[str, ...]) -> None:
            with _rebuilt_on_drift("graph", self._store.path):
                stats.append(index_vault(self._vault, schemas, self._store, paths=files))

        await run_sliced(batched(rels, _GRAPH_BATCH), batch, hold=lambda: guard, budget=_REINDEX_SLICE)
        async with guard:
            with _rebuilt_on_drift("graph", self._store.path):
                finish_full_walk(self._vault, schemas, self._store, stats)

    def ensure(self) -> None:
        """Nothing: boot indexes the graph and every write keeps it current."""


class SearchWriter(Protocol):
    """The writes the search sidecar takes — what deriving an index needs of it.

    Not :class:`~a2kay.services.search.index.SearchStore`, which also reads (``lex``,
    ``vec``, ``chunk``) and owns the SQLite connections. Only ``Retrieval`` needs the reading
    half; the write path needs these, plus the one question that decides a cold build,
    and saying so is what lets a test drive it with a spy instead of a real index on disk.
    """

    def is_built(self) -> bool: ...
    def build(self, vault: Path, schemas: dict[str, EntityType]) -> object: ...  # the real store returns BuildStats; this path ignores it
    def embed_pending(self) -> int: ...
    def update_file(self, vault: Path, rel: str, schemas: dict[str, EntityType]) -> None: ...
    def update_files(self, vault: Path, rels: Sequence[str], schemas: dict[str, EntityType]) -> None: ...
    def forget_files(self, is_gone: Callable[[str], bool]) -> None: ...
    def mark_rebuilt(self) -> None: ...
    def remove_file(self, rel: str) -> None: ...
    def restamp(self, levels: Mapping[str, int]) -> None: ...


class SearchIndex:
    """The lexical + vector chunks, derived from the vault's bodies."""

    def __init__(self, vault: Path, ontology: SchemaSource, store: SearchWriter) -> None:
        self._vault = vault
        self._ontology = ontology
        self._store = store

    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = ()) -> None:
        with _rebuilt_on_drift("search", getattr(self._store, "path", None)):
            for rel in removed:
                self._store.remove_file(rel)
            for rel in changed:
                self._store.update_file(self._vault, rel, self._ontology.schemas)

    async def rebuild(self, guard: WriteGuard) -> None:
        """Every file's chunks again, a batch of files at a time; embedding is the caller's (``embed_batch``).

        An index that was never built has nothing to refresh file by file, so it is built whole, in a
        thread, holding the guard as a cold build does.
        """
        schemas = self._ontology.schemas
        path = getattr(self._store, "path", None)
        if not self._store.is_built():
            async with guard:
                with _rebuilt_on_drift("search", path):
                    _ = await to_thread_joined(lambda: self._store.build(self._vault, schemas))
            return
        rels = await _listing(self._vault)

        def batch(files: tuple[str, ...]) -> None:
            with _rebuilt_on_drift("search", path):
                self._store.update_files(self._vault, files, schemas)

        await run_sliced(batched(rels, _SEARCH_BATCH), batch, hold=lambda: guard, budget=_REINDEX_SLICE)
        async with guard:
            with _rebuilt_on_drift("search", path):
                # A file the listing did not have but that is there and indexable was written since, and its
                # write indexed it: only a file that is gone is dropped.
                listed = set(rels)
                self._store.forget_files(lambda rel: rel not in listed and not _indexable_file(self._vault, rel))
                self._store.mark_rebuilt()

    def ensure(self) -> None:
        """The lexical build when cold — no model; embeddings are background work."""
        with _rebuilt_on_drift("search", getattr(self._store, "path", None)):
            if not self._store.is_built():
                self._store.build(self._vault, self._ontology.schemas)


class LevelSync:
    """Hands the graph's moved sensitivity levels to the search chunks (entity-sensitivity D4).

    Registered after both models, so it runs once the graph's derive pass and the search
    rows of the changed files are both done: a re-marked container moves the chunks of
    every file under it although none of those files changed.
    """

    def __init__(self, graph: GraphStore, search: SearchWriter) -> None:
        self._graph = graph
        self._search = search

    def _sync(self) -> None:
        with _rebuilt_on_drift("search", getattr(self._search, "path", None)):
            moved = self._graph.take_level_changes()
            # The uris that moved, stamped with the level they have now, not the one noted: a reindex notes a
            # change and a write can overtake it before this runs (a child moved out of its container).
            self._search.restamp(self._graph.levels(list(moved)) if moved else {})

    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = ()) -> None:  # noqa: ARG002 — the levels say what moved
        self._sync()

    async def rebuild(self, guard: WriteGuard) -> None:
        async with guard:
            self._sync()

    def ensure(self) -> None:
        self._sync()


class IndexSet:
    """Every derived model, refreshed together.

    One call reaches all of them, so a caller cannot refresh one and forget the
    other — which is the whole class of bug this replaces.
    """

    def __init__(self, *indexes: Index) -> None:
        self._indexes = indexes

    @classmethod
    def of(cls, vault: Path, ontology: SchemaSource, graph: GraphStore, search: SearchWriter | None) -> IndexSet:
        """The models a2kay derives. ``search`` is optional — the CLI and most unit
        tests run without a ``SearchStore``, and an absent model is simply not
        registered rather than special-cased at every call site."""
        indexes: list[Index] = [GraphIndex(vault, ontology, graph)]
        if search is not None:
            indexes.append(SearchIndex(vault, ontology, search))
            indexes.append(LevelSync(graph, search))
        return cls(*indexes)

    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = ()) -> None:
        for index in self._indexes:
            index.apply(changed=changed, removed=removed)

    async def rebuild(self, guard: WriteGuard) -> None:
        for index in self._indexes:
            await index.rebuild(guard)

    def ensure(self) -> None:
        for index in self._indexes:
            index.ensure()


__all__ = ["GraphIndex", "Index", "IndexSet", "LevelSync", "SchemaSource", "SearchIndex"]
