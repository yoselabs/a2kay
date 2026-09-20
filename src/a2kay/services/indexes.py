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
- The inverse: ``_mark_pending_if_projecting`` and the attachment writer refreshed
  search and not the graph — while ``projection_status`` is the *node column*
  ``GraphStore.pending()`` queues on, so the projection backstop went blind until
  the next full reindex.
- Pruning a deleted file's node lived only in ``reconcile``, so ``entity.delete``
  removed the file and left the node: ``query``, ``backlinks`` and ``resolve`` kept
  answering with a deleted entity until someone reconciled.

Four verbs also hand-paired the two calls, and the two that must not refresh each
carried a docstring explaining the absent call instead of simply not making one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from a2kay.services.graph_indexer import index_vault

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.search.index import SearchStore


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

    ``changed`` and ``removed`` are vault-relative paths and describe what the
    caller touched, never what the model must do about it: an implementation is
    free to re-derive more (the graph re-scans by content hash and reads
    ``changed`` only as a hint) but never less.
    """

    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = ()) -> None:
        """Bring this model up to date after those paths changed."""
        ...

    def rebuild(self) -> None:
        """Re-derive this model from the whole vault."""
        ...


class GraphIndex:
    """The entity graph, derived from the vault's frontmatter and links."""

    def __init__(self, vault: Path, ontology: SchemaSource, store: GraphStore) -> None:
        self._vault = vault
        self._ontology = ontology
        self._store = store

    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = ()) -> None:  # noqa: ARG002 — `changed` is a hint this model does not need
        # `changed` is ignored on purpose: the graph finds its own changed set by
        # comparing content hashes, so it re-derives exactly the entities that
        # differ whether or not the caller knew which ones those were. Trusting the
        # caller's list instead would miss an entity changed out of band.
        for node in self._store.nodes_at_paths(removed):
            self._store.delete_edges_from(node.uri)
            # Reified statement nodes are fileless and derived (reify-statements D7):
            # once the owner's file is gone no indexing pass can reach them, so the
            # delete path must prune them explicitly or they orphan.
            self._store.delete_derived_from(node.uri)
            self._store.delete_node(node.uri)
        # Incremental (incremental-reindex): an entity byte-identical to what is
        # indexed keeps its node AND its edges and is skipped. Re-deriving every
        # entity's edges on every write was O(vault) per write, O(n^2) per batch, and
        # the source of the DuckDB ART-index corruption seen in bulk writes.
        index_vault(self._vault, self._ontology.schemas, self._store, changed_only=True)

    def rebuild(self) -> None:
        index_vault(self._vault, self._ontology.schemas, self._store)


class SearchIndex:
    """The lexical + vector chunks, derived from the vault's bodies."""

    def __init__(self, vault: Path, ontology: SchemaSource, store: SearchStore) -> None:
        self._vault = vault
        self._ontology = ontology
        self._store = store

    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = ()) -> None:
        for rel in removed:
            self._store.remove_file(rel)
        for rel in changed:
            self._store.update_file(self._vault, rel, self._ontology.schemas)

    def rebuild(self) -> None:
        self._store.build(self._vault, self._ontology.schemas)


class IndexSet:
    """Every derived model, refreshed together.

    One call reaches all of them, so a caller cannot refresh one and forget the
    other — which is the whole class of bug this replaces.
    """

    def __init__(self, *indexes: Index) -> None:
        self._indexes = indexes

    @classmethod
    def of(cls, vault: Path, ontology: SchemaSource, graph: GraphStore, search: SearchStore | None) -> IndexSet:
        """The models a2kay derives. ``search`` is optional — the CLI and most unit
        tests run without a ``SearchStore``, and an absent model is simply not
        registered rather than special-cased at every call site."""
        indexes: list[Index] = [GraphIndex(vault, ontology, graph)]
        if search is not None:
            indexes.append(SearchIndex(vault, ontology, search))
        return cls(*indexes)

    def apply(self, *, changed: Sequence[str] = (), removed: Sequence[str] = ()) -> None:
        for index in self._indexes:
            index.apply(changed=changed, removed=removed)

    def rebuild(self) -> None:
        for index in self._indexes:
            index.rebuild()


__all__ = ["GraphIndex", "Index", "IndexSet", "SchemaSource", "SearchIndex"]
