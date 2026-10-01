"""Re-sync stale display names in ``[[anchor|name]]`` wikilinks (ADR 0030 D-4).

For each link that carries a display name, when the resolved target's current title
differs from it, the display text becomes the title. The anchor is never touched, so
link integrity is not at stake: a stale display name is not a broken link, which is why
this is operator maintenance and never on the write path. A second run changes nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from any_markdown import Markdown, WikiLink

from a2kay.services.files.walk import entity_of, iter_indexable, read_document

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.schema import EntityType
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
            new_body, n = _resync_body(doc.body, graph)
            if not n:
                continue
            entity = entity_of(vault, rel, doc, schemas)
            if entity is None:
                # Markdown no kind places has no store to write through; rewriting it
                # here would be a write behind the store's back. Counted, left alone.
                out.skipped_non_entity += 1
                continue
            store.save(entity.ref, body=new_body)
            out.links_updated += n
            out.changed.append(entity.ref)
    return out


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
        uri, _candidates = graph.resolve(link.anchor, source_type="unknown")
        if uri is None:
            return link.text
        node = graph.get_node(uri)
        if node is None or not node.title or node.title == link.name:
            return link.text
        count += 1
        return f"[[{link.anchor}|{node.title}]]"

    return Markdown(body).replace_wikilinks(repl).text, count


__all__ = ["Resync", "resync_link_names"]
