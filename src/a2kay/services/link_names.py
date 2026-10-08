"""Re-sync stale display names of anchored links (ADR 0030 D-4, links-as-values D6).

Two places hold a display name: a body ``[[type/id|name]]`` and a link field value stored
``[[type/id|Title]]`` — top level or inside an inline item. For each link anchored on
``type/id`` whose target's current title differs from its display text, the display text
becomes the title. The anchor is never touched, so link integrity is not at stake: a stale
display name is not a broken link, which is why this is operator maintenance and never on
the write path. A second run changes nothing.

It anchors nothing. A name-only link — ``[[Acme]]``, bound or waiting — is left as written:
anchoring is something only a write through a2kay does to its own entity (D7a), and a resync
writes bindings no agent confirmed into files nobody is editing through a2kay.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from any_markdown import Markdown, WikiLink

from a2kay.core.link import Link, map_links, render_link
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import parse_anchor
from a2kay.services.files.walk import entity_of, iter_indexable, read_document

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.core.uri import EntityURI
    from a2kay.services.entity_store import EntityStore
    from a2kay.services.graph_store import GraphStore


@dataclass
class Resync:
    """What one resync changed. ``changed`` is what the caller publishes events for."""

    links_updated: int = 0
    changed: list[EntityURI] = field(default_factory=list)
    skipped_non_entity: int = 0


async def resync_link_names(store: EntityStore, graph: GraphStore, schemas: dict[str, EntityType], vault: Path) -> Resync:
    """Rewrite every stale display name in the vault, through ``store``, under its write lock."""
    out = Resync()
    async with store.write():
        for path in iter_indexable(vault):
            rel = str(path.relative_to(vault))
            doc = read_document(vault, rel)  # one unreadable file must not stop the resync
            if doc is None:
                continue
            new_body, in_body = _resync_body(doc.body, graph)
            entity = entity_of(vault, rel, doc, schemas)
            schema = schemas.get(entity.type) if entity is not None else None
            fields: dict[str, Any] = {}
            in_fields = 0
            if entity is not None and schema is not None:
                fields, in_fields = _resync_fields(schema.fields, entity.fields, graph)
            if not in_body and not in_fields:
                continue
            if entity is None:
                # Markdown no kind places has no store to write through; rewriting it
                # here would be a write behind the store's back. Counted, left alone.
                out.skipped_non_entity += 1
                continue
            store.save(entity.ref, fields=fields, body=new_body if in_body else None)
            out.links_updated += in_body + in_fields
            out.changed.append(entity.ref)
    return out


def _title_of(graph: GraphStore, anchor: EntityURI) -> str | None:
    node = graph.get_node(str(anchor))
    return node.title if node is not None and node.title else None


def _resync_body(body: str, graph: GraphStore) -> tuple[str, int]:
    """``body`` with stale display names rewritten, and how many were.

    Rewrites through ``any_markdown``, the same scan the indexer and validation read
    with, so a ``[[anchor|name]]`` inside backticks or a fence stays verbatim — it
    documents the syntax, it is not a link to keep in sync.
    """
    count = 0

    def repl(link: WikiLink) -> str:
        nonlocal count
        if link.name is None:
            return link.text
        try:
            anchor = parse_anchor(link.anchor)
        except InvalidArgumentError:
            return link.text  # name-only: not anchored, so not this scan's to touch
        title = _title_of(graph, anchor)
        if title is None or title == link.name:
            return link.text
        count += 1
        return f"[[{link.anchor}|{title}]]"

    return Markdown(body).replace_wikilinks(repl).text, count


def _resync_fields(specs: Sequence[FieldSpec], values: Mapping[str, Any], graph: GraphStore) -> tuple[dict[str, Any], int]:
    """The link fields of ``values`` whose anchored links show a stale title, rewritten, and
    how many links changed. Inline items' link fields included; a field that needs nothing
    is not in the result."""
    count = 0

    def retitle(link: Link, _spec: FieldSpec, _where: str, _holder: Mapping[str, Any]) -> Link:
        nonlocal count
        if link.ref is None or link.bare:
            return link  # name-only or an old bare value: not anchored, so not this scan's
        title = _title_of(graph, link.ref)
        fresh = Link(ref=link.ref, text=title) if title is not None else link
        if render_link(fresh) == render_link(link):
            return link
        count += 1
        return fresh

    retitled = map_links(specs, values, retitle)
    return {s.name: retitled[s.name] for s in specs if s.name in retitled and retitled[s.name] != values.get(s.name)}, count


__all__ = ["Resync", "resync_link_names"]
