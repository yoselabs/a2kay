"""Inline items and link fields, indexed from what the ontology declares (ADR 0038).

A ``list[<inline kind>]`` field holds items stored in the owner's own frontmatter. Each
well-formed item becomes a node of that kind, owned by the entity (``derived_from``), with
an edge named after the field from owner to item. A link field — the entity's own or an
item's — becomes one edge per value, named after the field.

Nothing here names a kind or a field. What is an assessment, what is evidence and how strong it
is are the ontology's words; this module knows only "a list of inline items" and "a link".

Emits, never resolves: every link goes out pending and ``index_vault`` binds them after
the walk, like every other reference.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from a2kay.core.action_items import parse_section
from a2kay.core.link import Link, iter_links, parse_link
from a2kay.core.sections import section
from a2kay.core.uri import inline_uri
from a2kay.services.graph_edge_rules import emit_ref
from a2kay.services.graph_store import Edge

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from datetime import datetime

    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.services.graph_store import GraphWrites


@dataclass(frozen=True)
class InlineItem:
    """One well-formed item of an inline-kind field, ready to index."""

    uri: str
    kind: str
    field: FieldSpec
    title: str
    values: Mapping[str, Any]
    #: What the item is known by on its owner: ``#<id>`` when it authors one, else its
    #: key value (``<key> @ <at>`` when it states an ``at``). Its uri hashes this, and the owner → item edge is keyed by it.
    identity: str
    #: The span the item is dated by (its owner's, for a row derived from a body); ``None`` for an authored item.
    when: tuple[datetime, datetime, str] | None = None


def inline_fields(schema: EntityType | None) -> tuple[FieldSpec, ...]:
    """The kind's ``list[<inline kind>]`` fields that the ontology has expanded."""
    if schema is None:
        return ()
    return tuple(f for f in schema.fields if f.node_kind is not None and f.item_key is not None)


def inline_items(owner_uri: str, schema: EntityType | None, fm: Mapping[str, Any]) -> list[InlineItem]:
    """Every well-formed inline item in ``fm``, one per identity.

    Defensive by design: a non-list field, a non-mapping item, or an item without a
    non-empty key value is skipped — validation already reports these; the indexer must
    never stop the walk on one malformed item. Identity is the item's ``id`` when it has
    one, else its key value, plus its ``at`` when it holds one (several excerpts of one record
    differ by position), so two items with the same identity collapse to one node.
    """
    items: dict[str, InlineItem] = {}
    for spec in inline_fields(schema):
        if spec.derived:
            continue  # built from the body (see :func:`action_item_rows`), never read from frontmatter
        kind, key = cast("str", spec.node_kind), cast("str", spec.item_key)
        raw = fm.get(spec.name)
        if not isinstance(raw, list):
            continue
        for entry in cast("Sequence[object]", raw):
            if not isinstance(entry, dict):
                continue
            values = cast("Mapping[str, Any]", entry)
            title = values.get(key)
            if isinstance(title, Link):
                title = title.stored  # an item keyed by a link is known by the link as stored
            if not isinstance(title, str) or not title.strip():
                continue
            authored_id = values.get("id")
            authored = isinstance(authored_id, str | int) and str(authored_id).strip() != ""
            identity = f"#{authored_id}" if authored else title.strip()
            at = values.get("at")
            if not authored and isinstance(at, str) and at.strip():
                identity = f"{identity} @ {at.strip()}"  # one record cited at several positions: told apart by `at`
            uri = inline_uri(kind, owner_uri, identity)
            items[uri] = InlineItem(uri=uri, kind=kind, field=spec, title=title.strip(), values=values, identity=identity)
    return list(items.values())


def link_values(fields: Sequence[FieldSpec], values: Mapping[str, Any]) -> Iterable[tuple[str, Link]]:
    """``(field name, link)`` for every link in one of ``fields``' link fields.

    Top level only: an inline item's links are its own node's edges. A value the file
    storage could not read as a link is ``link_format``'s to report, never an edge.
    """
    for _where, spec, value in iter_links([f for f in fields if f.link_target is not None], values):
        if isinstance(value, Link):
            yield spec.name, value


def emit_link(store: GraphWrites, source_uri: str, field_name: str, link: Link) -> None:
    """One waiting edge named after the field, keyed on what the link names.

    A value stored ``[[…]]`` is a wikilink; a bare value an old file holds is a
    ``frontmatter_ref``, which binds the same way and is never reported as broken.
    """
    emit_ref(store, source_uri, field_name, link.anchor, origin="frontmatter_ref" if link.bare else "wikilink")


def index_item_edges(owner_uri: str, item: InlineItem, store: GraphWrites) -> int:
    """The owner → item edge, then one edge per value of the item's link fields.

    Returns how many edges were emitted."""
    store.upsert_edge(
        Edge(source_uri=owner_uri, edge_type=item.field.name, key=item.identity, text=item.identity, origin="derived", target_uri=item.uri),
    )
    emitted = 1
    for field_name, link in link_values(item.field.fields or (), item.values):
        emit_link(store, item.uri, field_name, link)
        emitted += 1
    return emitted


__all__ = ["InlineItem", "action_item_rows", "emit_link", "index_item_edges", "inline_fields", "inline_items", "link_values"]


def action_item_rows(
    owner_uri: str,
    schema: EntityType | None,
    fm: Mapping[str, Any],
    body: str,
    when: tuple[datetime, datetime, str] | None,
) -> list[InlineItem]:
    """One row per line of the owner's Action items section (ADR 0075), a pure function of its body and frontmatter.

    Two lines with the same text are one row. A section the grammar cannot read yields the lines it can: the write
    rule keeps the rest out, and the doctor reports a file that arrived with one.
    """
    spec = next((f for f in inline_fields(schema) if f.derived), None)
    if spec is None or schema is None or schema.action_items is None:
        return []
    found = section(body, schema.action_items)
    if found is None:
        return []
    owner_ref = owner_uri.removeprefix("kay://entity/")
    conversation = parse_link(f"[[{owner_ref}]]", {owner_ref.partition("/")[0]})
    rows: dict[str, InlineItem] = {}
    reviewed = fm.get("actions_reviewed")
    for item in parse_section(found).items:
        decision = cast("dict[str, object]", reviewed).get(item.key) if isinstance(reviewed, dict) else None
        values: dict[str, Any] = {
            "text": item.text,
            "status": "reviewed" if decision in ("confirmed", "waiting", "done", "not_mine", "dismissed") else item.state,
            "owed_by": item.owner,
            "line_key": item.key,
            "conversation": conversation,
            "started_at": fm.get("started_at"),
            "projects": fm.get("projects"),
            "trust": fm.get("trust"),
            "due": item.due,
        }
        uri = inline_uri(spec.node_kind or "", owner_uri, item.text)
        rows[uri] = InlineItem(uri, spec.node_kind or "", spec, item.text, values, item.text, when)
    return list(rows.values())
