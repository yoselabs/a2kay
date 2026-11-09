"""The state of a task's immutable action-item origin, derived from the graph."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.link import Link

if TYPE_CHECKING:
    from a2kay.core.entity import Entity
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph_store import GraphReads


def source_line_gone(entity: Entity, graph: GraphReads, visibility: Visibility) -> bool | None:
    """Whether the origin still occurs, without exposing a withheld conversation's state."""
    origin = entity.fields.get("source_action") if entity.type == "task" else None
    if not isinstance(origin, dict):
        return None
    target, key = origin.get("conversation"), origin.get("line_key")
    if not isinstance(target, Link) or not isinstance(key, str):
        return None
    uri = f"kay://entity/{target.anchor}"
    source = graph.get_node(uri)
    if source is None:
        return True
    if not visibility.admits(source.sensitivity_eff):
        return None
    return not graph.query_nodes(type_="action_item", outgoing_of=uri, where={"line_key": key}, limit=1)
