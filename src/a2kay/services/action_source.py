"""The state of a task's immutable action-item origin, derived from the graph."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.action_items import parse_section
from a2kay.core.link import Link

if TYPE_CHECKING:
    from a2kay.core.entity import Entity
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph_store import GraphReads


def action_origin(entity: Entity) -> tuple[str, str] | None:
    """The ``(conversation anchor, line key)`` a task was filed from, or ``None`` when it was not filed from a minutes line.

    A review writes the line as the task's excerpt of its conversation (ADR 0075): the key is the quote's own key, so a
    reworded or relabelled line keeps it. A task the retired review wrote still carries ``source_action``, read the same way.
    """
    if entity.type != "task":
        return None
    legacy = entity.fields.get("source_action")
    if isinstance(legacy, dict):
        target, key = legacy.get("conversation"), legacy.get("line_key")
        if isinstance(target, Link) and isinstance(key, str):
            return target.anchor, key
    for excerpt in entity.fields.get("excerpts") or []:
        record, quote = (excerpt.get("record"), excerpt.get("quote")) if isinstance(excerpt, dict) else (None, None)
        if not isinstance(record, Link) or not record.anchor.startswith("conversation/") or not isinstance(quote, str):
            continue
        parsed = parse_section(quote).items
        if len(parsed) == 1:
            return record.anchor, parsed[0].key
    return None


def source_line_gone(entity: Entity, graph: GraphReads, visibility: Visibility) -> bool | None:
    """Whether the origin still occurs, without exposing a withheld conversation's state."""
    origin = action_origin(entity)
    if origin is None:
        return None
    conversation, key = origin
    uri = f"kay://entity/{conversation}"
    source = graph.get_node(uri)
    if source is None:
        return True
    if not visibility.admits(source.sensitivity_eff):
        return None
    return not graph.query_nodes(type_="action_item", outgoing_of=uri, where={"line_key": key}, limit=1)
