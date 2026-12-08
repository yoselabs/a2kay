"""Node queries: a keyset page with its sort value, a facet count, the matching uris."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlite_sidecar import from_text

from a2kay.core.sensitivity import FULL
from a2kay.services.graph.store.base import whole
from a2kay.services.graph.store.model import NODE_COLUMNS_N, FacetOn, Node, NodeRow, row_to_node
from a2kay.services.graph.store.nodes import NodeStore
from a2kay.services.graph.store.query import QUERY_WHERE_FIELDS, NodeFilter, Predicate, Sort
from a2kay.services.graph.store.sql import where_sql

if TYPE_CHECKING:
    from collections.abc import Sequence

    from a2kay.core.sensitivity import Visibility

#: Stands in for "no limit" in :meth:`PagingStore.contains`, which has no pagination
#: contract of its own but delegates to :meth:`PagingStore.query_nodes`.
_UNBOUNDED_LIMIT = 1_000_000


class PagingStore(NodeStore):
    """The structured queries: ``contains`` and ``query_nodes`` for internal enumeration, ``query_page`` and ``facet`` for a caller."""

    @whole
    def contains(self, parent_uri: str, *, transitive: bool = True) -> list[Node]:
        """Nodes nested inside ``parent_uri`` (the inverse of ``contained_in``).

        Defaults to a transitive rollup (graph-index D-D): a top container reaches
        grandchildren through nested containers. Pass ``transitive=False`` for direct
        children only (e.g. cardinality-per-parent enforcement, which must never count
        a same-typed grandchild against this parent). Delegates to :meth:`query_nodes`
        (no SQL duplication); ``_UNBOUNDED_LIMIT`` stands in for "no limit".
        """
        return self.query_nodes(parent_uri=parent_uri, transitive=transitive, limit=_UNBOUNDED_LIMIT)

    @whole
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
    ) -> list[Node]:
        """Structured node query folding ``list_``/``contains``/``backlinks``/``outgoing``.

        Compiles to PARAMETERIZED SQL — every value binds as a ``?`` placeholder.
        A structural ``where`` key (:data:`QUERY_WHERE_FIELDS`) filters on its physical
        node column (the whitelisted name is safe to inline; the value binds). Any other
        key filters generically via ``node_prop`` (generic-node-properties D4), with BOTH
        the key and the value bound as parameters — no identifier is interpolated on that
        path, and an unknown key simply matches the nodes that carry that property (none,
        when no node does). All filters combine with logical ``AND``. The join shapes
        mirror :meth:`contains` (parent), :meth:`backlinks` (backlinks_of), and
        :meth:`outgoing` (outgoing_of).

        ``parent_uri`` defaults to the same transitive rollup as :meth:`contains` (D-D);
        pass ``transitive=False`` for direct children only. Ignored without ``parent_uri``.

        Pagination is KEYSET, not offset: ``after_uri`` resumes after the last uri the
        previous page returned, which the ``ORDER BY`` makes total. An offset shifts under
        any concurrent write — a row inserted before the window makes the next page repeat
        one row and drop another — and this store is written by the verbs, the jobs and the
        fs-watcher while a reader pages through it.
        """
        found = NodeFilter.compile(
            type_=type_,
            parent_uri=parent_uri,
            backlinks_of=backlinks_of,
            outgoing_of=outgoing_of,
            where=where,
            predicates=(),
            transitive=transitive,
            visibility=FULL,  # an internal enumeration (composition, cardinality); see GraphReads
        )
        clauses, params = list(found.clauses), list(found.params)
        if after_uri is not None:
            clauses.append("n.uri > ?")
            params.append(after_uri)
        sql = found.cte + f"SELECT {NODE_COLUMNS_N} FROM node n{found.joins}{where_sql(clauses)} ORDER BY n.uri LIMIT ?"  # noqa: S608 — fixed SQL; values bind
        rows = self._all(NodeRow, sql, [*found.cte_params, *params, limit])
        return [row_to_node(r) for r in rows]

    @whole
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
    ) -> tuple[list[tuple[Node, object]], int]:
        """One ordered window of nodes, each with its sort value, and the total match count.

        The typed sibling of :meth:`query_nodes` (02-time-and-order). ``predicates`` are
        already checked against the ontology by the caller — this store knows SQL, not
        kinds. The order is ``sort`` then ``uri``, NULLs last both ways, so the window is
        total and ``after = (sort value, uri)`` resumes it by keyset: equal sort values page
        by uri, and a node with no value for the sort field comes after every one that has.
        ``total`` counts the same filter without the keyset. ``edge_type`` narrows a link
        walk; ``within`` keeps only those uris (the entities a text matched).
        """
        found = NodeFilter.compile(
            type_=type_,
            parent_uri=parent_uri,
            backlinks_of=backlinks_of,
            outgoing_of=outgoing_of,
            where=None,
            predicates=predicates,
            transitive=transitive,
            edge_type=edge_type,
            within=within,
            visibility=visibility,
        )
        base = f"FROM node n{found.joins}{where_sql(found.clauses)}"
        (total,) = self._one(tuple[int], f"{found.cte}SELECT count(*) {base}", [*found.cte_params, *found.params]) or (0,)
        sort_sql, sort_params = sort.expression()
        keyset, keyset_params = sort.after(after)
        direction = "DESC" if sort.descending else "ASC"
        sql = (
            f"{found.cte}SELECT * FROM (SELECT {NODE_COLUMNS_N}, {sort_sql} AS sort_key {base}) q"  # noqa: S608 — fixed SQL; values bind
            f"{where_sql([keyset] if keyset else [])} ORDER BY sort_key {direction} NULLS LAST, uri LIMIT ?"
        )
        rows = self._all(
            tuple[*NodeRow, str | int | float | None], sql, [*found.cte_params, *sort_params, *found.params, *keyset_params, limit]
        )
        timed = sort.kind in {"time", "when"}
        return [(row_to_node(r[:-1]), from_text(r[-1]) if timed and isinstance(r[-1], str) else r[-1]) for r in rows], total

    @whole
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
    ) -> list[tuple[str | None, int]]:
        """The match set of :meth:`query_page`'s filter counted by one field.

        Up to ``limit`` ``(value, count)``, count descending then value; an entity with no
        value counts under ``None``; a list field counts each element; a link field's value
        is its target uri (the text as written while it waits).
        """
        found = NodeFilter.compile(
            type_=type_,
            parent_uri=parent_uri,
            backlinks_of=backlinks_of,
            outgoing_of=outgoing_of,
            where=None,
            predicates=predicates,
            transitive=transitive,
            edge_type=edge_type,
            within=within,
            visibility=visibility,
        )
        join_params: list[object] = []
        if facet.kind == "column":
            if facet.field not in QUERY_WHERE_FIELDS:
                msg = f"not a node column: {facet.field}"
                raise ValueError(msg)
            value, join = f"n.{facet.field}", ""
        elif facet.kind == "link":
            value = "coalesce(f.target_uri, f.text)"
            join = " LEFT JOIN edge f ON f.source_uri = n.uri AND f.edge_type = ?"
            join_params.append(facet.field)
        else:
            value = "f.value"
            join = " LEFT JOIN node_prop f ON f.node_uri = n.uri AND f.key = ?"
            join_params.append(facet.field)
        sql = (
            f"{found.cte}SELECT {value} AS v, count(DISTINCT n.uri) AS c FROM node n{found.joins}{join}"  # noqa: S608 — fixed SQL; values bind
            f"{where_sql(found.clauses)} GROUP BY v ORDER BY c DESC, v NULLS LAST LIMIT ?"
        )
        rows = self._all(tuple[str | int | float | None, int], sql, [*found.cte_params, *join_params, *found.params, limit])
        return [(None if v is None else str(v), c) for v, c in rows]

    @whole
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
    ) -> set[str]:
        """Every uri :meth:`query_page`'s filter matches — the candidates a text is ranked over."""
        found = NodeFilter.compile(
            type_=type_,
            parent_uri=parent_uri,
            backlinks_of=backlinks_of,
            outgoing_of=outgoing_of,
            where=None,
            predicates=predicates,
            transitive=transitive,
            edge_type=edge_type,
            visibility=visibility,
        )
        sql = f"{found.cte}SELECT n.uri FROM node n{found.joins}{where_sql(found.clauses)}"  # noqa: S608 — fixed SQL; values bind
        return {r[0] for r in self._all(tuple[str], sql, [*found.cte_params, *found.params])}
