"""An entity as ``read`` returns it — one builder, every consumer (mcp-wire-v2 D3, D19).

The ``read`` verb, a ``version_conflict``'s ``details.current`` and the
``kay://entity/{type}/{id}`` resource all show the same entity the same way, so the shape
is built here once: the effective fields with links as ``{ref, title}``, the budgeted body,
the typed ``meta``, the containment chain (``ancestors``) and the authored links of the
entity in one list (``links``), capped, with ``link_counts`` when anything was left out.

Everything but the body comes from the graph index: the titles of the ancestors and of the
linked entities are joined in one query, never read per row.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from any_markdown import Markdown

from a2kay.core.entity import format_timestamp
from a2kay.core.lean_reply import wire_json
from a2kay.core.schema import effective_fields
from a2kay.core.schema.aspects import aspect_fields, removed_keys
from a2kay.core.schema.coerce import opt_str
from a2kay.core.sensitivity import level_of, rank, require_visible
from a2kay.core.typed_errors import UnknownSectionError
from a2kay.core.uri import resolution_key
from a2kay.core.vault import sections
from a2kay.core.version import partial
from a2kay.services.action_source import source_line_gone
from a2kay.services.addressing import ref_of
from a2kay.services.effective_trust import cites, effective_trust
from a2kay.services.graph.store import CONTAINED_IN, MENTION
from a2kay.services.links.resolution import mask_withheld_links, read_view
from a2kay.wire.models import AttachmentInfo, BodySize, EntityMeta, EntityRead, LinkRow, OutlineEntry, ProjectionInfo, RefTitle

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping

    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import GraphReads, LinkEnd

#: How many links a read lists; the rest are counted (05-read-granularity §4.2).
LINKS_SHOWN = 20
#: Rows each ``(edge, dir)`` group gets before the rest are filled in order, so one big
#: group cannot hide every other (reads-fill-the-budget: an assessment showed 19
#: ``counter_evidence`` rows and none of its 19 ``evidence``).
GROUP_SHARE = 2
#: Fields a plain read leaves out for size and names in ``omitted_fields``; ``"*"`` has them.
#: ``extra`` held up to 48 KB of migration leftovers and was 17% of all read bytes.
OMITTED_FIELDS = ("extra",)
#: The type a waiting link is counted under in ``link_counts``.
WAITING = "waiting"
_ENTITY = "kay://entity/"
#: What a cut view adds besides its lead and rows: ``,"outline":[]`` and ``,"truncated":true``.
_CUT_BYTES = 30
#: The `,"body":` a reply gains when its body is filled in: the envelope is measured without one, an empty body being left out.
_BODY_KEY_BYTES = 10


def entity_level(entity: Entity, schema: EntityType | None, graph: GraphReads) -> int:
    """``entity``'s effective rank: what the graph derived, never below what its own file and
    kind say — a write the graph has not seen yet is not shown as less than it is."""
    node = graph.get_node(str(entity.ref))
    own = max(rank(opt_str(entity.fields.get("sensitivity"))), rank(schema.sensitivity) if schema is not None else 0)
    return max(own, node.sensitivity_eff if node is not None else 0)


def entity_view(
    entity: Entity,
    schema: EntityType | None,
    graph: GraphReads,
    *,
    section: str | None = None,
    aspect: str | None = None,
    installed: Collection[str] | None = None,
    outline: bool = False,
    full: bool = False,
    visibility: Visibility,
    line_keys: Callable[[str], frozenset[str]] | None = None,
) -> EntityRead:
    """``entity`` as ``read`` returns it; ``section`` picks one part of a long body, ``outline``
    describes the body instead of sending it (:func:`_outline_view`).

    The whole response stays within :data:`~a2kay.core.vault.sections.READ_BYTES` (read-fits-a-client):
    the envelope is built first and the body gets what is left, whole or as its lead and an
    outline. A named ``section`` is a lean read (:func:`_section_view`); ``"*"`` is the whole
    entity with the whole body, whatever its size. ``full`` is a plain read with the whole body, whatever
    its size (the owner API only; the agent's budget is the point of the cut).

    Under ``visibility`` (entity-sensitivity): an entity it does not admit is refused; a
    field declared above it is left out and named in ``withheld_fields``; a link, an
    ancestor and a body wikilink to a withheld entity show its ref only.

    A plain read names the aspects the entity has (``meta.aspects``) and leaves their fields out;
    ``aspect`` is a read of that aspect's fields alone and ``"*"`` has every field. ``installed``
    are the plugins the vault has: the prefixed fields of any other are kept data, left out of a
    plain read like ``extra`` and named in ``omitted_fields``.
    """
    uri = str(entity.ref)
    level = entity_level(entity, schema, graph)
    require_visible(level, entity.ref.anchor, visibility)
    if outline:
        return _outline_view(entity, level)
    if section is not None and section.strip() and section != sections.ALL:
        return _section_view(entity, graph, section, level, visibility)
    effective, _ = effective_fields(entity.fields, schema)
    hidden = sorted(
        f.name
        for f in (schema.fields if schema is not None else ())
        if f.sensitivity and not visibility.admits(f.sensitivity) and f.name in effective
    )
    effective = {k: v for k, v in effective.items() if k not in hidden}
    shown = read_view(graph, uri, schema, effective, visibility=visibility)
    fields = {k: v for k, v in shown.items() if k not in {"title", "handle"}}
    if aspect is not None:
        return _aspect_view(entity, aspect, level, hidden, {k: v for k, v in fields.items() if k in aspect_fields(schema, aspect)})
    kept = removed_keys(fields, installed) if installed is not None else []
    omitted: list[str] = sorted([*(k for k in OMITTED_FIELDS if k in fields), *kept]) if section != sections.ALL else []
    own_aspects = set(aspect_fields(schema)) if section != sections.ALL else set()
    fields = {k: v for k, v in fields.items() if k not in omitted and k not in own_aspects}
    links, counts, cut = link_rows(graph, uri, entity.body, visibility=visibility, held=fields)
    chain = graph.ancestors(uri, visibility=visibility)
    children = graph.child_counts([n.uri for n in chain] + [f"{_ENTITY}{r.ref}" for r in links if r.ref], visibility=visibility)
    links = [r.model_copy(update={"children": children.get(f"{_ENTITY}{r.ref}")}) if r.ref else r for r in links]
    meta = meta_of(entity)
    if cites(schema) and (trust := effective_trust(graph, uri, visibility=visibility)) is not None:
        meta = meta.model_copy(update={"effective_trust": trust})
    envelope = EntityRead(
        ref=entity.ref.anchor,
        type=entity.type,
        id=entity.id,
        handle=schema.handle_label(entity.fields.get("handle")) if schema is not None else None,
        title=entity.title,
        source_line_gone=source_line_gone(entity, graph, visibility, line_keys),
        sensitivity=level_of(level),
        withheld_fields=hidden or None,
        omitted_fields=omitted or None,
        ancestors=[
            RefTitle(
                ref=ref_of(n.uri),
                title=n.title,
                children=children.get(n.uri) if visibility.admits(n.sensitivity_eff) else None,
                sensitivity=level_of(n.sensitivity_eff),
            )
            for n in chain
        ],
        fields=fields,
        meta=meta,
        links=links,
        link_counts=counts,
        links_cut=cut,
    )
    if section == sections.ALL or full:
        return envelope.model_copy(update={"body": mask_withheld_links(graph, uri, entity.body, visibility)})
    room = sections.READ_BYTES - _wire_bytes(envelope) - _BODY_KEY_BYTES
    return _with_body(envelope, sections.budgeted(entity.body, budget=room, room=room - _CUT_BYTES), graph, uri, visibility)


def _aspect_view(entity: Entity, aspect: str, level: int, hidden: list[str], fields: dict[str, object]) -> EntityRead:
    """One aspect as ``read(ref, aspect=<name>)`` returns it: its fields and a minimal header.

    Like one section it shows part of the entity, so its version cannot carry a body write.
    """
    return EntityRead(
        ref=entity.ref.anchor,
        type=entity.type,
        id=entity.id,
        title=entity.title,
        sensitivity=level_of(level),
        withheld_fields=hidden or None,
        aspect=aspect,
        fields=fields,
        meta=EntityMeta(version=partial(meta_of(entity).version)),
    )


def _outline_view(entity: Entity, level: int) -> EntityRead:
    """The body described, not sent (a2kay-6x01.5): its lines and characters, and an
    outline of every section (its line parts when it has no heading), with the section header.

    The caller has not seen the body, so the version cannot carry a body write, as after one section.
    """
    body = entity.body
    parts = sections.outline(body) or sections.line_parts(body, sections.PART_BYTES)
    return EntityRead(
        ref=entity.ref.anchor,
        type=entity.type,
        id=entity.id,
        title=entity.title,
        sensitivity=level_of(level),
        size=BodySize(lines=len(body.splitlines()), chars=len(body)),
        outline=[OutlineEntry(id=s.id, heading=s.heading, level=s.level, chars=s.chars) for s in parts] or None,
        meta=EntityMeta(version=partial(meta_of(entity).version)),
    )


def _section_view(entity: Entity, graph: GraphReads, section: str, level: int, visibility: Visibility) -> EntityRead:
    """One section as ``read(ref, section=<id>)`` returns it: the section and a minimal header
    (ref, title, version, the section id). The caller has the fields and links from the plain
    read it took the id from, so they are not sent again (read-fits-a-client D5)."""
    header = EntityRead(
        ref=entity.ref.anchor,
        type=entity.type,
        id=entity.id,
        title=entity.title,
        sensitivity=level_of(level),
        section=section,
        # One section is never the whole body: its version cannot carry a body write.
        meta=EntityMeta(version=partial(meta_of(entity).version)),
    )
    room = sections.READ_BYTES - _wire_bytes(header) - _BODY_KEY_BYTES
    view = sections.budgeted_section(entity.body, section, budget=room, room=room - _CUT_BYTES)
    if view is None and not section.startswith("lines:"):
        # The outline's id is the heading's slug; a caller who read the heading, in any case, means that section.
        view = sections.budgeted_section(entity.body, sections.slug(section.strip()), budget=room, room=room - _CUT_BYTES)
    if view is None:
        msg = f"unknown_section: {section!r} — pick an id from the read's outline"
        allowed = sections.hint(entity.body)
        raise UnknownSectionError(msg, hint=f"sections: {', '.join(allowed)}", details={"section": section, "allowed": allowed})
    return _with_body(header, view, graph, str(entity.ref), visibility)


def _with_body(read: EntityRead, view: sections.View, graph: GraphReads, uri: str, visibility: Visibility) -> EntityRead:
    """``read`` carrying ``view``: its body (withheld links masked), its outline, ``meta.truncated``."""
    update: dict[str, object] = {"body": mask_withheld_links(graph, uri, view.body, visibility)}
    if view.outline:
        update["outline"] = [OutlineEntry(id=s.id, heading=s.heading, level=s.level, chars=s.chars) for s in view.outline]
    if view.truncated:
        # A body sent back with this version would delete what the cut left out (update-edits-body).
        update["meta"] = read.meta.model_copy(update={"truncated": True, "version": partial(read.meta.version)})
    return read.model_copy(update=update)


def _wire_bytes(read: EntityRead) -> int:
    """What ``read`` costs on the wire: its compact JSON, UTF-8, as the MCP client receives it."""
    return len(wire_json(read.model_dump(mode="json")).encode())


def meta_of(entity: Entity) -> EntityMeta:
    """The entity's server-owned envelope, as the wire shows it."""
    meta = entity.meta
    if meta is None:
        return EntityMeta()
    return EntityMeta(
        created=format_timestamp(meta.created) if meta.created is not None else None,
        updated=format_timestamp(meta.updated) if meta.updated is not None else None,
        version=meta.version,
        attachments=[
            AttachmentInfo(
                name=a.name,
                media_type=a.media_type,
                size=a.size,
                role=a.role,
                sha256=a.sha256,
                projection=ProjectionInfo.model_validate(a.projection.model_dump(exclude={"lost"})) if a.projection is not None else None,
            )
            for a in meta.attachments
        ],
        aspects=list(meta.aspects) or None,
    )


def link_rows(
    graph: GraphReads, uri: str, body: str = "", *, visibility: Visibility, held: Mapping[str, object] | None = None
) -> tuple[list[LinkRow], dict[str, int] | None, int | None]:
    """The authored links of ``uri`` as rows, capped at :data:`LINKS_SHOWN`, their counts, and how many rows the cap left out.

    Containment is never a row (the parent is ``ancestors``, the children ``find(parent=…)``)
    and neither is an edge to or from an inline item. Rows are distinct on
    ``(ref, edge, dir)`` — a waiting one on its text — and ordered: link fields before
    ``mention``; a link field ``out`` before ``in``, a mention ``in`` before ``out`` (an
    outgoing mention is in the body already); then by edge, then by ref. Past the cap, each
    ``(edge, dir)`` group keeps its first :data:`GROUP_SHARE` rows and the rest fill in that
    order. ``link_counts`` is set whenever a link was left out: a child, or a row past the
    cap. A child ``visibility`` withholds is in neither.

    A mention row is left out where a field holds the ref (out) or another edge links it the same way: the body writes it.

    ``held`` are the fields the read shows: an outgoing link a field there already holds, by that
    field's name, is not a row again (a2kay-6cwt.21: each such value was sent twice, as ``{ref, title}``
    and as a row, and the rows took the cap from the links no field shows). A field the read leaves
    out (an aspect's, ``extra``) holds nothing, so its links stay rows.
    """
    sources = _mention_sources(body)
    shown = _held_by_edge(held)
    rows: dict[tuple[str, str, str], LinkRow] = {}
    children = 0
    counted: dict[str, set[str]] = {}
    ends = [e for e in graph.link_ends(uri, visibility=visibility) if not (e.other_derived or e.origin == "derived")]
    # A mention says no more where a field or another edge already links the same ref the same way (a2kay-6cwt run 3).
    linked = {(ref_of(e.other), e.dir) for e in ends if e.other is not None and e.edge_type not in {MENTION, CONTAINED_IN}}
    for end in ends:
        if end.edge_type == CONTAINED_IN:
            # A child the caller cannot see is not counted (entity-sensitivity D7): the count
            # is the one `find(parent=…)` and the row's `children` give.
            if end.dir == "in" and visibility.admits(end.other_level):
                children += 1
                _count(counted, end)
            continue
        row = _row(end, sources, visibility)
        if _is_held(row, shown) or (row.edge == MENTION and row.ref is not None and (row.ref, row.dir) in linked):
            continue
        key = (row.ref or f"?{row.title}", row.edge, row.dir)
        if key not in rows:
            rows[key] = row
            _count(counted, end)
    ordered = sorted(rows.values(), key=_row_order)
    if not children and len(ordered) <= LINKS_SHOWN:
        return ordered, None, None
    counts = {key: len(others) for key, others in sorted(counted.items())}
    shown = _shared(ordered)
    return shown, counts, len(ordered) - len(shown) or None


def made_links(graph: GraphReads, uri: str, *, visibility: Visibility) -> dict[str, list[str]]:
    """The links an entity holds in its link fields, by field: each target's ref, or the text of one still waiting.

    What a create reports as made: no mention (the body shows those), no containment (the ref's path does), no
    inline item. A target ``visibility`` withholds is named by its ref alone, as a link row does.
    """
    made: dict[str, list[str]] = {}
    for end in graph.link_ends(uri, visibility=visibility):
        if end.dir != "out" or end.edge_type in {MENTION, CONTAINED_IN} or end.other_derived or end.origin == "derived":
            continue
        target = ref_of(end.other) if end.other is not None else end.text
        if target not in made.setdefault(end.edge_type, []):
            made[end.edge_type].append(target)
    return {edge: sorted(targets) for edge, targets in sorted(made.items())}


def _held_by_edge(held: Mapping[str, object] | None) -> dict[str, set[str]]:
    """The refs each shown field names, by field name."""
    return {name: _held_refs(value) for name, value in (held or {}).items()}


def _is_held(row: LinkRow, shown: Mapping[str, set[str]]) -> bool:
    """Whether an outgoing ``row`` is a link a shown field holds, by its own edge or (a mention) by any field."""
    if row.ref is None or row.dir != "out":
        return False
    return row.ref in shown.get(row.edge, ()) or (row.edge == MENTION and any(row.ref in refs for refs in shown.values()))


def _held_refs(value: object) -> set[str]:
    """The refs a field's shown value names: ``{ref, title}``, or a list of them."""
    if isinstance(value, dict):
        ref = cast("dict[str, object]", value).get("ref")
        return {ref} if isinstance(ref, str) else set()
    if isinstance(value, list):
        return set().union(*(_held_refs(v) for v in cast("list[object]", value)))
    return set()


def _row_order(r: LinkRow) -> tuple[bool, bool, str, str, str]:
    first = "in" if r.edge == MENTION else "out"
    return (r.edge == MENTION, r.dir != first, r.edge, r.ref or "", r.title or "")


def _shared(ordered: list[LinkRow]) -> list[LinkRow]:
    """:data:`LINKS_SHOWN` of ``ordered``: every group's first rows, then the rest in order."""
    groups: dict[tuple[str, str], list[int]] = {}
    for i, row in enumerate(ordered):
        groups.setdefault((row.edge, row.dir), []).append(i)
    taken = [i for members in groups.values() for i in members[:GROUP_SHARE]][:LINKS_SHOWN]
    chosen = set(taken)
    for i in range(len(ordered)):
        if len(chosen) >= LINKS_SHOWN:
            break
        chosen.add(i)
    return [ordered[i] for i in sorted(chosen)]


def _row(end: LinkEnd, sources: dict[str, str], visibility: Visibility) -> LinkRow:
    ref = ref_of(end.other) if end.other is not None else None
    level = level_of(end.other_level) if end.other is not None else None
    if ref is not None and not visibility.admits(end.other_level):
        # A stub: the ref and the level, and a mention's source as the body now shows it.
        return LinkRow(ref=ref, edge=end.edge_type, dir=end.dir, text=ref if end.edge_type == MENTION else None, sensitivity=level)
    text = None
    if end.edge_type == MENTION:
        text = sources.get(end.key, end.text) if end.dir == "out" else end.text
    # A waiting link has no title to show but the text it was written as.
    title = end.other_title if end.other is not None else (text or end.text)
    return LinkRow(ref=ref, title=title, edge=end.edge_type, dir=end.dir, text=text, sensitivity=level)


def _count(counted: dict[str, set[str]], end: LinkEnd) -> None:
    kind = end.other_type if end.other is not None and end.other_type else WAITING
    counted.setdefault(f"{end.dir}:{kind}:{end.edge_type}", set()).add(end.other or f"?{end.text}")


def _mention_sources(body: str) -> dict[str, str]:
    """Each body wikilink's source as written (``project/85|Acme``), by the key it binds by."""
    out: dict[str, str] = {}
    if not body or "[[" not in body:
        return out
    for link in Markdown(body).wikilinks:
        source = link.anchor if link.name is None else f"{link.anchor}|{link.name}"
        out.setdefault(resolution_key(link.anchor), source)
    return out


def current_view(entity: Entity, schema: EntityType | None, graph: GraphReads, *, visibility: Visibility) -> dict[str, object]:
    """The entity as a ``version_conflict`` carries it in ``details.current``: the read's
    shape, JSON-safe, so the caller redoes its edit without another read. An entity the
    caller may not see is its ref, level and version only: a write is not a read."""
    level = entity_level(entity, schema, graph)
    if not visibility.admits(level):
        return {"ref": entity.ref.anchor, "sensitivity": level_of(level), "meta": {"version": meta_of(entity).version}}
    dumped: dict[str, object] = entity_view(entity, schema, graph, section=sections.ALL, visibility=visibility).model_dump(mode="json")
    return dumped


__all__ = ["LINKS_SHOWN", "current_view", "entity_level", "entity_view", "link_rows", "meta_of"]
