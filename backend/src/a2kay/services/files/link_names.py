from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from any_markdown import Markdown, WikiLink

from a2kay.core.link import Link, map_links, render_link
from a2kay.core.sliced import run_sliced
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import parse_anchor
from a2kay.vaultfiles.walk import entity_of, iter_indexable, read_document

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
    try:
        text = (vault / rel).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None
    if "[[" not in text and "ref" not in text:
        return None
    doc = read_document(vault, rel)
    if doc is None:
        return None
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
    count = 0

    def repl(link: WikiLink) -> str:
        nonlocal count
        if link.name is None:
            return link.text
        try:
            anchor = parse_anchor(link.anchor)
        except InvalidArgumentError:
            return link.text
        title = _title_of(graph, anchor)
        if title is None or title == link.name:
            return link.text
        count += 1
        return f"[[{link.anchor}|{title}]]"

    return Markdown(body).replace_wikilinks(repl).text, count


def _resync_fields(specs: Sequence[FieldSpec], values: Mapping[str, object], graph: GraphStore) -> tuple[dict[str, object], int]:
    count = 0

    def retitle(link: Link, _spec: FieldSpec, _where: str, _holder: Mapping[str, object]) -> Link:
        nonlocal count
        if link.ref is None or link.bare:
            return link
        title = _title_of(graph, link.ref)
        fresh = Link(ref=link.ref, text=title) if title is not None else link
        if render_link(fresh) == render_link(link):
            return link
        count += 1
        return fresh

    retitled = map_links(specs, values, retitle)
    return {s.name: retitled[s.name] for s in specs if s.name in retitled and retitled[s.name] != values.get(s.name)}, count


__all__ = ["Resync", "resync_link_names"]
