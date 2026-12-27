"""Duplicates in the graph: copies of one entity, and twins that share a name (ADR 0090).

Two kinds, found over every file-backed node the index holds:

- an **exact** duplicate has the same kind, parent, fields, body and attachments as another (the create
  fingerprint, :func:`a2kay.core.vault.fingerprint.create_fingerprint`): nothing tells the two apart but an id;
- a **twin** has the same kind, title and parent as another, and is not a copy of it: the rule a write
  refuses (``duplicate_entity``, ADR 0052), found after the fact in what a merge brought in.

Which copy stays is the caller's: :func:`survivor` prefers the one the remote already holds.
"""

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
    """Each set of two or more entities with the same create fingerprint, the nodes of a group in uri order."""
    by_content: dict[tuple[str, str], list[Node]] = defaultdict(list)
    for node in _entities(graph):
        if node.create_fp:
            by_content[(node.type, node.create_fp)].append(node)
    return [sorted(group, key=lambda n: n.uri) for group in by_content.values() if len(group) > 1]


def twin_groups(graph: GraphReads) -> list[list[Node]]:
    """Each set of two or more entities of one kind sharing a title under one parent, copies of each other left out
    (:func:`exact_groups` has them)."""
    by_title: dict[tuple[str, str], list[Node]] = defaultdict(list)
    for node in _entities(graph):
        if node.title and normalized_title(node.title):
            by_title[(node.type, normalized_title(node.title))].append(node)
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
    """The copy that stays: one the remote already holds (nobody else has built on the other), else the first by uri."""

    def held(node: Node) -> bool:
        return node.path is not None and published(node.path)

    return min(group, key=lambda n: (not held(n), n.uri))


def _entities(graph: GraphReads) -> list[Node]:
    return [n for n in graph.all_nodes(visibility=FULL) if n.derived_from is None and n.path]


def _scope_of(graph: GraphReads, uri: str) -> str:
    parents = [e.target_uri for e in graph.outgoing(uri) if e.edge_type == CONTAINED_IN and e.target_uri is not None]
    return addressing.ref_of(parents[0]) if parents else ""
