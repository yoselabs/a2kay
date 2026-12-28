from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.calls.action_items import parse_section
from a2kay.core.link import Link
from a2kay.core.vault.sections import section

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.core.entity import Entity
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import GraphReads


def action_origin(entity: Entity) -> tuple[str, str] | None:
    if entity.type != "task":
        return None
    held = entity.fields.get("excerpts")
    excerpts: list[object] = list(held) if isinstance(held, list) else []
    for excerpt in excerpts:
        record, quote = (excerpt.get("record"), excerpt.get("quote")) if isinstance(excerpt, dict) else (None, None)
        if not isinstance(record, Link) or not record.anchor.startswith("conversation/") or not isinstance(quote, str):
            continue
        parsed = parse_section(quote).items
        if len(parsed) == 1:
            return record.anchor, parsed[0].key
    return None


def section_line_keys(body: str, heading: str) -> frozenset[str]:
    text = section(body, heading)
    return frozenset(item.key for item in parse_section(text).items) if text is not None else frozenset()


def source_line_gone(
    entity: Entity,
    graph: GraphReads,
    visibility: Visibility,
    line_keys: Callable[[str], frozenset[str]] | None,
) -> bool | None:
    origin = action_origin(entity)
    if origin is None:
        return None
    conversation, key = origin
    source = graph.get_node(f"kay://entity/{conversation}")
    if source is None:
        return True
    if not visibility.admits(source.sensitivity_eff) or line_keys is None:
        return None
    return key not in line_keys(conversation)
