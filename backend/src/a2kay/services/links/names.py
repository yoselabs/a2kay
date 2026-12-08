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
from typing import TYPE_CHECKING

from any_markdown import Markdown, WikiLink

from a2kay.core.link import Link, map_links, render_link
from a2kay.core.sliced import run_sliced
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import parse_anchor
from a2kay.services.files.walk import entity_of, iter_indexable, read_document

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.core.uri import EntityURI
    from a2kay.services.entity.store import EntityStore
    from a2kay.services.graph.store import GraphStore


@dataclass
class Resync:
    """What one resync changed. ``changed`` is what the caller publishes events for."""

    links_updated: int = 0
    changed: list[EntityURI] = field(default_factory=list)
    skipped_non_entity: int = 0


@dataclass
class _Plan:
    """What one file needs: the entity it is, its rewritten body and link fields, and how many links change."""

    entity: Entity | None
    body: str | None
    fields: dict[str, object]
    links: int


def _plan(
    vault: Path,
    rel: str,
    schemas: dict[str, EntityType],
    graph: GraphStore,
    containers: dict[str, EntityURI | None] | None = None,
) -> _Plan | None:
    """The rewrite ``rel`` needs, or ``None`` when it needs none (or cannot be read).

    Reads the file and the graph as they are now; nothing here is remembered, so the same call made
    later, under the write lock, sees what has changed since and plans from that.
    """
    try:
        text = (vault / rel).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None
    # A link needs `[[`; the one other spelling a link field can take is a `{ref, title}` mapping.
    # A file with neither has nothing to retitle, and is not worth a parse (the walk is the cost).
    if "[[" not in text and "ref" not in text:
        return None
    doc = read_document(vault, rel)  # one unreadable file must not stop the resync
    if doc is None:
        return None
    # A display name needs a `|`: without one the body scan changes nothing, so skip its markdown parse.
    new_body, in_body = _resync_body(doc.body, graph) if "|" in doc.body else (doc.body, 0)
    entity = entity_of(vault, rel, doc, schemas, containers)
    schema = schemas.get(entity.type) if entity is not None else None
    fields: dict[str, object] = {}
    in_fields = 0
    if entity is not None and schema is not None:
        fields, in_fields = _resync_fields(schema.fields, entity.fields, graph)
    if not in_body and not in_fields:
        return None
    return _Plan(entity=entity, body=new_body if in_body else None, fields=fields, links=in_body + in_fields)


async def resync_link_names(store: EntityStore, graph: GraphStore, schemas: dict[str, EntityType], vault: Path) -> Resync:
    """Rewrite every stale display name in the vault, through ``store``, in slices of the write lock.

    Two phases, so no writer waits for the walk. The first reads every file and holds nothing: it
    only finds the files that need a rewrite, which is almost none. The second takes the store's
    write lock for a slice at a time and, for each file found, plans again from the file and the
    graph as they are then, and saves what that plan says. A file an agent changed in between is
    rewritten from its new content, or not at all if it no longer needs it; a file that moved or went
    is skipped. What the walk could not see is a link that went stale after its file was read (its
    target retitled meanwhile): the next run finds it, as it finds any retitle.
    """
    out = Resync()
    containers: dict[str, EntityURI | None] = {}
    found: list[str] = []

    def scan(path: Path) -> None:
        rel = str(path.relative_to(vault))
        if _plan(vault, rel, schemas, graph, containers) is not None:
            found.append(rel)

    await run_sliced(iter_indexable(vault), scan)

    def rewrite(rel: str) -> None:
        plan = _plan(vault, rel, schemas, graph)
        if plan is None:
            return
        if plan.entity is None:
            # Markdown no kind places has no store to write through; rewriting it
            # here would be a write behind the store's back. Counted, left alone.
            out.skipped_non_entity += 1
            return
        store.save(plan.entity.ref, fields=plan.fields, body=plan.body)
        out.links_updated += plan.links
        out.changed.append(plan.entity.ref)

    await run_sliced(found, rewrite, hold=store.write)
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


def _resync_fields(specs: Sequence[FieldSpec], values: Mapping[str, object], graph: GraphStore) -> tuple[dict[str, object], int]:
    """The link fields of ``values`` whose anchored links show a stale title, rewritten, and
    how many links changed. Inline items' link fields included; a field that needs nothing
    is not in the result."""
    count = 0

    def retitle(link: Link, _spec: FieldSpec, _where: str, _holder: Mapping[str, object]) -> Link:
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
