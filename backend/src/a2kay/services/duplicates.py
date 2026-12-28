from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL
from a2kay.services import addressing
from a2kay.services.content_checks import normalized_title
from a2kay.services.graph.store import CONTAINED_IN

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.services.graph.store import GraphReads, Node


def exact_groups(graph: GraphReads) -> list[list[Node]]:
    by_content: dict[tuple[str, str], list[Node]] = defaultdict(list)
    for node in _entities(graph):
        if node.create_fp:
            by_content[node.type, node.create_fp].append(node)
    return [sorted(group, key=lambda n: n.uri) for group in by_content.values() if len(group) > 1]


def twin_groups(graph: GraphReads) -> list[list[Node]]:
    by_title: dict[tuple[str, str], list[Node]] = defaultdict(list)
    for node in _entities(graph):
        if node.title and normalized_title(node.title):
            by_title[node.type, normalized_title(node.title)].append(node)
    found: list[list[Node]] = []
    for group in by_title.values():
        if len(group) < 2:
            continue
        by_scope: dict[str, list[Node]] = defaultdict(list)
        for node in group:
            by_scope[_scope_of(graph, node.uri)].append(node)
        for same in by_scope.values():
            distinct = {n.create_fp or n.uri for n in same}
            if len(same) > 1 and len(distinct) > 1:
                found.append(sorted(same, key=lambda n: n.uri))
    return found


def survivor(group: list[Node], published: Callable[[str], bool]) -> Node:

    def held(node: Node) -> bool:
        return node.path is not None and published(node.path)

    return min(group, key=lambda n: (not held(n), n.uri))


def _entities(graph: GraphReads) -> list[Node]:
    return [n for n in graph.all_nodes(visibility=FULL) if n.derived_from is None and n.path]


def _scope_of(graph: GraphReads, uri: str) -> str:
    parents = [e.target_uri for e in graph.outgoing(uri) if e.edge_type == CONTAINED_IN and e.target_uri is not None]
    return addressing.ref_of(parents[0]) if parents else ""
