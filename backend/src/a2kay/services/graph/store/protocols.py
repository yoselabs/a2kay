"""The two narrow faces of the graph store a caller holds: only the reads, or only the writes extraction needs."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence
    from datetime import datetime

    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store.model import Activity, Edge, FacetOn, LinkEnd, Node, Overview
    from a2kay.services.graph.store.query import Predicate, Sort


class GraphReads(Protocol):
    """What a caller that only reads the graph may ask (architecture review candidate 4).

    The graph router, the meta and search routers, the discovery presenters, ``Retrieval``
    and the evidence matcher hold the store as this. None of them writes, and holding
    the narrower type makes a write from one of them a type error rather than a habit.
    Maintenance verbs (``admin``) and the indexer hold the concrete store.

    Every read that enumerates, ranks, counts or titles takes a ``visibility`` with no
    default (entity-sensitivity D5): the type checker names each caller, and each chooses.
    Point lookups (``get_node``, ``resolve``) and edge lists (``backlinks``, ``outgoing``)
    do not; their nodes carry ``sensitivity`` and an agent-facing caller joins through a
    read that filters.
    """

    def get_node(self, uri: str) -> Node | None: ...
    def all_nodes(self, *, visibility: Visibility) -> list[Node]: ...
    def nodes_at_paths(self, rels: Sequence[str]) -> list[Node]: ...
    def nodes_at_uris(self, uris: Sequence[str], *, visibility: Visibility) -> list[Node]: ...
    def nodes_named(self, text: str, *, visibility: Visibility) -> list[Node]: ...
    def along_path(self, text: str) -> list[str]: ...
    def recent_nodes(
        self,
        *,
        limit: int,
        visibility: Visibility,
        types: Sequence[str] | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> list[tuple[Node, str | None, str | None]]: ...
    def levels(self, uris: Sequence[str]) -> dict[str, int]: ...
    def activity(self, *, since: str, today: str, visibility: Visibility) -> Activity: ...
    def kind_links(self, *, visibility: Visibility, until: str | None = None) -> dict[tuple[str, str], int]: ...
    def kind_alone(self, *, visibility: Visibility, until: str | None = None) -> dict[str, int]: ...
    def overview(
        self, *, kinds: Sequence[str] | None, since: str | None, until: str | None, min_degree: int, limit: int, visibility: Visibility
    ) -> Overview: ...
    def query_nodes(
        self,
        *,
        type_: str | None = None,
        parent_uri: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        where: dict[str, str] | None = None,
        limit: int,
        after_uri: str | None = None,
        transitive: bool = True,
    ) -> list[Node]: ...
    def query_page(
        self,
        *,
        type_: str | Sequence[str] | None = None,
        parent_uri: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        predicates: Sequence[Predicate] = (),
        sort: Sort,
        limit: int,
        after: tuple[object, str] | None = None,
        transitive: bool = True,
        edge_type: str | None = None,
        within: Sequence[str] | None = None,
        visibility: Visibility,
    ) -> tuple[list[tuple[Node, object]], int]: ...
    def facet(
        self,
        facet: FacetOn,
        *,
        type_: str | Sequence[str] | None = None,
        parent_uri: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        predicates: Sequence[Predicate] = (),
        transitive: bool = True,
        edge_type: str | None = None,
        within: Sequence[str] | None = None,
        limit: int = 20,
        visibility: Visibility,
    ) -> list[tuple[str | None, int]]: ...
    def field_values(self, uris: Sequence[str], props: Sequence[str], links: Sequence[str]) -> dict[str, dict[str, list[str]]]: ...
    def match_uris(
        self,
        *,
        type_: str | Sequence[str] | None = None,
        parent_uri: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        predicates: Sequence[Predicate] = (),
        transitive: bool = True,
        edge_type: str | None = None,
        visibility: Visibility,
    ) -> set[str]: ...
    def link_ends(self, uri: str, *, visibility: Visibility) -> list[LinkEnd]: ...
    def child_counts(self, uris: Sequence[str], *, visibility: Visibility) -> dict[str, int]: ...
    def nodes_prefixed(self, text: str, *, visibility: Visibility, limit: int | None = ...) -> list[Node]: ...
    def aliases_matching(self, uris: Sequence[str], text: str) -> dict[str, str]: ...
    def ancestors(self, uri: str, *, visibility: Visibility) -> list[Node]: ...
    def created_with(self, type_: str, fingerprint: str) -> list[str]: ...
    def same_body(self, type_: str, digest: str) -> list[str]: ...
    def contains(self, parent_uri: str, *, transitive: bool = True) -> list[Node]: ...
    def backlinks(self, target_uri: str) -> list[Edge]: ...
    def outgoing(self, source_uri: str) -> list[Edge]: ...
    def pending(self) -> list[str]: ...
    def pending_edges(self) -> list[Edge]: ...
    def edges_of_type(
        self, edge_type: str, *, source_type: str | None = None, limit: int, after: tuple[str, str] | None = None, visibility: Visibility
    ) -> list[Edge]: ...
    def broken_refs(self) -> list[Edge]: ...
    def broken_refs_seen(self, *, visibility: Visibility) -> list[Edge]: ...
    def waiting_refs(self) -> list[Edge]: ...
    def resolve(
        self, link_text: str, source_type: str, *, kinds: Collection[str] | None = None, scope: str | None = None
    ) -> tuple[str | None, list[tuple[str, float]]]: ...
    def props_for(self, uri: str) -> dict[str, list[str]]: ...
    def edge_count(self) -> int: ...
    def max_numeric_id(self, type_: str) -> int: ...
    def max_handle(self, parent_uri: str) -> int: ...
    def pick(self, uris: Sequence[str], scope: str | None) -> tuple[str | None, list[str]]: ...


class GraphWrites(Protocol):
    """What the extraction pass may do to the graph: emit rows, never read.

    ``_index_edges_for`` and the edge rules it calls see one entity's file and emit its
    edges pending; binding happens once after the walk (a2kay-i7v). Holding the store as
    this makes a read during extraction a type error; the refusing-store test in
    ``test_extraction_never_resolves.py`` still catches one reached some other way.
    """

    def upsert_edge(self, edge: Edge) -> None: ...
    def set_prop(
        self, node_uri: str, key: str, value: str, *, num: float | None = None, t_lo: datetime | None = None, t_hi: datetime | None = None
    ) -> None: ...
