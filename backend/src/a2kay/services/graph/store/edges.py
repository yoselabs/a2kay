from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Literal, cast

from a2kay.services.graph.store.base import whole
from a2kay.services.graph.store.model import (
    AUTHORED_SQL,
    CONTAINED_IN,
    EDGE_COLUMNS,
    Edge,
    EdgeRow,
    LinkEnd,
    Node,
    Origin,
    row_to_edge,
)
from a2kay.services.graph.store.nodes import NodeStore
from a2kay.services.graph.store.sql import MAX_CONTAINMENT_DEPTH

if TYPE_CHECKING:
    from collections.abc import Sequence

    from a2kay.core.sensitivity import Visibility


class EdgeStore(NodeStore):
    @whole
    def link_ends(self, uri: str, *, visibility: Visibility) -> list[LinkEnd]:
        rows = self._all(
            tuple[str, str, str, str, str, str | None, str | None, str | None, int, int],
            """
            SELECT 'out', e.edge_type, e.key, e.text, e.origin, e.target_uri, n.type, n.title, n.derived_from IS NOT NULL,
                   coalesce(n.sensitivity_eff, 0)
            FROM edge e LEFT JOIN node n ON n.uri = e.target_uri WHERE e.source_uri = ?
            UNION ALL
            SELECT 'in', e.edge_type, e.key, e.text, e.origin, e.source_uri, n.type, n.title, n.derived_from IS NOT NULL,
                   coalesce(n.sensitivity_eff, 0)
            FROM edge e LEFT JOIN node n ON n.uri = e.source_uri WHERE e.target_uri = ?
            """,
            [uri, uri],
        )
        return [
            LinkEnd(
                dir=cast("Literal['in', 'out']", d),
                edge_type=t,
                key=k,
                text=x,
                origin=cast("Origin", o),
                other=other,
                other_type=other_kind,
                other_title=title if visibility.admits(level) else None,
                other_derived=bool(derived),
                other_level=level,
            )
            for d, t, k, x, o, other, other_kind, title, derived, level in rows
        ]

    @whole
    def ancestors(self, uri: str, *, visibility: Visibility) -> list[Node]:
        chain: list[Node] = []
        seen = {uri}
        current = uri
        for _ in range(MAX_CONTAINMENT_DEPTH):
            row = self._one(
                tuple[str],
                "SELECT target_uri FROM edge WHERE source_uri = ? AND edge_type = 'contained_in' AND target_uri IS NOT NULL "
                "ORDER BY target_uri LIMIT 1",
                [current],
            )
            if row is None or row[0] in seen:
                break
            node = self.get_node(row[0])
            if node is None:
                break
            chain.append(node if visibility.admits(node.sensitivity_eff) else replace(node, title=None))
            seen.add(node.uri)
            current = node.uri
        return list(reversed(chain))

    def upsert_edge(self, edge: Edge) -> None:
        self._exec(
            f"""
            INSERT INTO edge ({EDGE_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (source_uri, edge_type, key) DO UPDATE SET
                target_uri = COALESCE(excluded.target_uri, target_uri),
                source_span = COALESCE(source_span, excluded.source_span)
            """,  # noqa: S608
            [edge.source_uri, edge.edge_type, edge.key, edge.text, edge.origin, edge.target_uri, edge.source_span],
        )
        self._written.add(edge.source_uri)
        if edge.edge_type == CONTAINED_IN:
            self._moved.add(edge.source_uri)

    def edge_count(self) -> int:
        row = self._one(tuple[int], "SELECT count(*) FROM edge")
        return row[0] if row else 0

    def delete_edges_from(self, source_uri: str) -> None:
        if self._one(tuple[int], "SELECT 1 FROM edge WHERE source_uri = ? AND edge_type = 'contained_in'", [source_uri]):
            self._moved.add(source_uri)
        self._exec("DELETE FROM edge WHERE source_uri = ?", [source_uri])

    def _edges(self, where: str, params: Sequence[object] = ()) -> list[Edge]:
        rows = self._all(
            EdgeRow,
            f"SELECT {EDGE_COLUMNS} FROM edge WHERE {where} ORDER BY source_uri, edge_type, key",  # noqa: S608
            list(params),
        )
        return [row_to_edge(r) for r in rows]

    def backlinks(self, target_uri: str) -> list[Edge]:
        return self._edges("target_uri = ?", [target_uri])

    def outgoing(self, source_uri: str) -> list[Edge]:
        return self._edges("source_uri = ?", [source_uri])

    def edges_of_type(
        self,
        edge_type: str,
        *,
        source_type: str | None = None,
        limit: int,
        after: tuple[str, str] | None = None,
        visibility: Visibility,
    ) -> list[Edge]:
        where = [
            "e.edge_type = ?",
            "coalesce((SELECT s.sensitivity_eff FROM node s WHERE s.uri = e.source_uri), 0) <= ?",
            "(e.target_uri IS NULL OR coalesce((SELECT t.sensitivity_eff FROM node t WHERE t.uri = e.target_uri), 0) <= ?)",
        ]
        params: list[object] = [edge_type, visibility.ceiling, visibility.ceiling]
        if source_type is not None:
            where.append("EXISTS (SELECT 1 FROM node n WHERE n.uri = e.source_uri AND n.type = ?)")
            params.append(source_type)
        if after is not None:
            where.append("(e.source_uri, e.key) > (?, ?)")
            params.extend(after)
        cols = ", ".join(f"e.{c.strip()}" for c in EDGE_COLUMNS.split(","))
        rows = self._all(
            EdgeRow,
            f"SELECT {cols} FROM edge e WHERE {' AND '.join(where)} ORDER BY e.source_uri, e.key LIMIT ?",  # noqa: S608
            [*params, limit],
        )
        return [row_to_edge(r) for r in rows]

    def pending_edges(self) -> list[Edge]:
        return self._edges(f"target_uri IS NULL AND origin IN {AUTHORED_SQL}")

    def broken_refs(self) -> list[Edge]:
        return self._edges("target_uri IS NULL AND origin = 'wikilink'")

    def waiting_refs(self) -> list[Edge]:
        return self._edges("target_uri IS NULL AND origin = 'frontmatter_ref'")

    def broken_refs_seen(self, *, visibility: Visibility) -> list[Edge]:
        return self._edges(
            "target_uri IS NULL AND origin = 'wikilink' AND source_uri IN (SELECT uri FROM node WHERE sensitivity_eff <= ?)",
            [visibility.ceiling],
        )
