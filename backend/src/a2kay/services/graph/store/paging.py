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

_UNBOUNDED_LIMIT = 1_000_000


class PagingStore(NodeStore):
    @whole
    def contains(self, parent_uri: str, *, transitive: bool = True) -> list[Node]:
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
        found = NodeFilter.compile(
            type_=type_,
            parent_uri=parent_uri,
            backlinks_of=backlinks_of,
            outgoing_of=outgoing_of,
            where=where,
            predicates=(),
            transitive=transitive,
            visibility=FULL,
        )
        clauses, params = list(found.clauses), list(found.params)
        if after_uri is not None:
            clauses.append("n.uri > ?")
            params.append(after_uri)
        sql = found.cte + f"SELECT {NODE_COLUMNS_N} FROM node n{found.joins}{where_sql(clauses)} ORDER BY n.uri LIMIT ?"  # noqa: S608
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
            f"{found.cte}SELECT * FROM (SELECT {NODE_COLUMNS_N}, {sort_sql} AS sort_key {base}) q"  # noqa: S608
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
            f"{found.cte}SELECT {value} AS v, count(DISTINCT n.uri) AS c FROM node n{found.joins}{join}"  # noqa: S608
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
        sql = f"{found.cte}SELECT n.uri FROM node n{found.joins}{where_sql(found.clauses)}"  # noqa: S608
        return {r[0] for r in self._all(tuple[str], sql, [*found.cte_params, *found.params])}
