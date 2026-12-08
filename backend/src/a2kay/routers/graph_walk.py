"""The breadth-first walk behind ``graph.walk``: the nodes reached within some steps of one entity, and the edges between them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.wire.models import WalkEdge, WalkResult

if TYPE_CHECKING:
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import GraphReads


def walk_graph(
    graph: GraphReads, start: str, *, steps: int, edge_filter: list[str] | None, limit: int, visibility: Visibility
) -> WalkResult:
    visited: set[str] = {start}
    edges_seen: list[WalkEdge] = []
    seen_keys: set[tuple[str | None, str | None, str]] = set()
    frontier = [start]
    truncated = False
    for _ in range(max(1, steps)):
        next_frontier: list[str] = []
        for node_uri in frontier:
            reached = [
                e for e in [*graph.outgoing(node_uri), *graph.backlinks(node_uri)] if not (edge_filter and e.edge_type not in edge_filter)
            ]
            ends = {end for e in reached if (end := e.target_uri if e.source_uri == node_uri else e.source_uri) is not None}
            levels = graph.levels(sorted(ends))  # one read for the node's whole neighbourhood
            for e in reached:
                neighbor = e.target_uri if e.source_uri == node_uri else e.source_uri
                if neighbor is None or not visibility.admits(levels.get(neighbor, 0)):
                    continue
                if neighbor not in visited and len(visited) >= max(1, limit):
                    truncated = True
                    continue
                key = (e.source_uri, e.target_uri, e.edge_type)
                if key not in seen_keys:  # two spellings of one link are one edge walked
                    seen_keys.add(key)
                    edges_seen.append(WalkEdge(source_uri=e.source_uri, target_uri=e.target_uri, edge_type=e.edge_type))
                if neighbor not in visited:
                    visited.add(neighbor)
                    next_frontier.append(neighbor)
        frontier = next_frontier
    named = graph.nodes_at_uris(sorted(visited), visibility=visibility)
    titles = {n.uri: n.title or n.id for n in named}
    return WalkResult(nodes=sorted(visited), titles=titles, edges=edges_seen, truncated=truncated)
