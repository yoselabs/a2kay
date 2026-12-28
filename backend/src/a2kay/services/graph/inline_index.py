from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from a2kay.core.link import Link, iter_links
from a2kay.core.uri import inline_uri
from a2kay.services.graph.edge_rules import emit_ref
from a2kay.services.graph.store import Edge

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from datetime import datetime

    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.services.graph.store import GraphWrites


@dataclass(frozen=True)
class InlineItem:
    """One well-formed item of an inline-kind field, ready to index."""

    uri: str
    kind: str
    field: FieldSpec
    title: str
    values: Mapping[str, object]
    identity: str
    when: tuple[datetime, datetime, str] | None = None


def inline_fields(schema: EntityType | None) -> tuple[FieldSpec, ...]:
    if schema is None:
        return ()
    return tuple(f for f in schema.fields if f.node_kind is not None and f.item_key is not None)


def inline_items(owner_uri: str, schema: EntityType | None, fm: Mapping[str, object]) -> list[InlineItem]:
    items: dict[str, InlineItem] = {}
    for spec in inline_fields(schema):
        kind, key = cast("str", spec.node_kind), cast("str", spec.item_key)
        raw = fm.get(spec.name)
        if not isinstance(raw, list):
            continue
        for entry in cast("Sequence[object]", raw):
            if not isinstance(entry, dict):
                continue
            values = cast("Mapping[str, object]", entry)
            title = values.get(key)
            if isinstance(title, Link):
                title = title.stored
            if not isinstance(title, str) or not title.strip():
                continue
            authored_id = values.get("id")
            authored = isinstance(authored_id, str | int) and str(authored_id).strip() != ""
            identity = f"#{authored_id}" if authored else title.strip()
            at = values.get("at")
            if not authored and isinstance(at, str) and at.strip():
                identity = f"{identity} @ {at.strip()}"
            uri = inline_uri(kind, owner_uri, identity)
            items[uri] = InlineItem(uri=uri, kind=kind, field=spec, title=title.strip(), values=values, identity=identity)
    return list(items.values())


def link_values(fields: Sequence[FieldSpec], values: Mapping[str, object]) -> Iterable[tuple[str, Link]]:
    for _where, spec, value in iter_links([f for f in fields if f.link_target is not None], values):
        if isinstance(value, Link):
            yield spec.name, value


def emit_link(store: GraphWrites, source_uri: str, field_name: str, link: Link) -> None:
    emit_ref(store, source_uri, field_name, link.anchor, origin="frontmatter_ref" if link.bare else "wikilink")


def index_item_edges(owner_uri: str, item: InlineItem, store: GraphWrites) -> int:
    store.upsert_edge(
        Edge(source_uri=owner_uri, edge_type=item.field.name, key=item.identity, text=item.identity, origin="derived", target_uri=item.uri),
    )
    emitted = 1
    for field_name, link in link_values(item.field.fields or (), item.values):
        emit_link(store, item.uri, field_name, link)
        emitted += 1
    return emitted


__all__ = ["InlineItem", "emit_link", "index_item_edges", "inline_fields", "inline_items", "link_values"]
