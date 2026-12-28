from __future__ import annotations

import logging
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, cast

from any_markdown import Markdown
from lean_wire import is_empty
from partial_time import interval

from a2kay.core.entity import format_timestamp, server_owned_frontmatter
from a2kay.core.link import Link
from a2kay.core.schema import effective_fields
from a2kay.core.schema.coerce import opt_str, str_seq
from a2kay.core.sensitivity import FULL, rank
from a2kay.core.vault.fingerprint import create_fingerprint
from a2kay.services.content_checks import body_digest
from a2kay.services.graph.edge_rules import emit_ref, wikilink_anchor
from a2kay.services.graph.inline_index import (
    InlineItem,
    emit_link,
    index_item_edges,
    inline_fields,
    inline_items,
    link_values,
)
from a2kay.services.graph.store import MENTION, REFERENCES, GraphStore, GraphWrites, Node, Prop
from a2kay.services.graph.store_schema import ATTACHMENT_SHA, NODE_FIELD_COLUMNS
from a2kay.vaultfiles.identity import type_of
from a2kay.vaultfiles.walk import iter_stored, read_entity

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
    from pathlib import Path

    from a2kay.core.entity import Meta
    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.vaultfiles.walk import StoredEntity, VaultReader

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class IndexStats:
    nodes_upserted: int
    edges_upserted: int
    walked: frozenset[str] = frozenset()
    stamps: Mapping[str, tuple[int, int]] = field(default_factory=dict)


def ids_written_twice(
    nodes: Iterable[Node],
    schema_for: Callable[[str], EntityType | None],
) -> list[tuple[Node, str, str]]:
    out: list[tuple[Node, str, str]] = []
    for node in nodes:
        schema = schema_for(node.type)
        if schema is None or not node.path or is_empty(node.declared_id):
            continue
        captures = schema.placement.match(node.path)
        if captures is None:
            continue
        path_id = captures.get("id")
        if not path_id:
            continue
        out.append((node, str(node.declared_id), path_id))
    return out


def type_mismatches(
    nodes: Iterable[Node],
    schemas: dict[str, EntityType],
) -> list[tuple[Node, str, str]]:
    out: list[tuple[Node, str, str]] = []
    for node in nodes:
        if not node.path or is_empty(node.declared_type):
            continue
        path_type = type_of(node.path, {}, schemas)
        if path_type is None:
            continue
        declared = str(node.declared_type)
        if declared != path_type:
            out.append((node, declared, path_type))
    return out


def _declared(value: object) -> str | None:
    return None if is_empty(value) else str(value)


def _identity_keys(fm: dict[str, object], schema: EntityType | None) -> tuple[str | None, tuple[str, ...]]:
    handle = schema.handle_label(fm.get("handle")) if schema is not None else None
    return opt_str(fm.get("legal_name")), (*str_seq(fm.get("aliases")), *([handle] if handle else []))


def _prune_unwalked(store: GraphStore, walked: set[str], schemas: Mapping[str, EntityType], vault: Path | None = None) -> None:
    for node in store.all_nodes(visibility=FULL):
        if node.path and node.uri not in walked:
            if vault is not None and (held := read_entity(vault, node.path, schemas)) is not None and str(held.ref) == node.uri:
                continue
            store.delete_edges_from(node.uri)
            store.delete_derived_from(node.uri)
            store.delete_node(node.uri)
        elif node.derived_from is not None and not node.path:
            owner = store.get_node(node.derived_from)
            schema = schemas.get(owner.type) if owner is not None else None
            if owner is None or schema is None or not inline_fields(schema):
                store.delete_edges_from(node.uri)
                store.delete_node(node.uri)


def _derive_edges(store: GraphStore, discovered: Sequence[tuple[str, dict[str, object], str, list[InlineItem], EntityType | None]]) -> int:
    edges_upserted = 0
    for uri, fm, body, items, schema in discovered:
        with store.transaction():
            store.delete_edges_from(uri)
            edges_upserted += _index_edges_for(uri, fm, body, items, schema, store=store)
    return edges_upserted


def _entity_node(stored: StoredEntity, meta: Meta, schema: EntityType | None, legal_name: str | None, aliases: tuple[str, ...]) -> Node:
    entity = stored.entity
    fields = entity.fields
    title = fields.get("title")
    stamps = server_owned_frontmatter(entity)
    when = domain_time(fields, schema, stamps.get("created"))
    return Node(
        uri=meta.uri,
        type=entity.type,
        id=entity.id,
        title=str(title) if title else None,
        path=stored.rel,
        content_hash=meta.version,
        projection_pending=any(a.projection is not None and a.projection.status == "pending" for a in meta.attachments),
        legal_name=legal_name,
        aliases=aliases,
        props=(
            *_frontmatter_props({**fields, **stamps}, schema.fields if schema is not None else None),
            *((ATTACHMENT_SHA, a.sha256) for a in meta.attachments if a.sha256),
        ),
        declared_id=stored.declared_id,
        declared_type=stored.declared_type,
        when_lo=when[0] if when else None,
        when_hi=when[1] if when else None,
        when_source=when[2] if when else None,
        create_fp=create_fingerprint(
            entity.type,
            f"{entity.parent.type}/{entity.parent.id}" if entity.parent is not None else None,
            fields,
            entity.body,
            [a.sha256 for a in meta.attachments if a.sha256],
        ),
        body_digest=body_digest(entity.body),
        sensitivity_own=rank(opt_str(fields.get("sensitivity"))),
    )


def _sweep_items(store: GraphStore, uri: str, schema: EntityType | None, fields: Mapping[str, object]) -> list[InlineItem]:
    with store.transaction():
        store.delete_derived_from(uri)
        items = inline_items(uri, schema, fields)
        for item in items:
            store.upsert_node(
                Node(
                    uri=item.uri,
                    type=item.kind,
                    id=item.uri.rsplit("/", 1)[-1],
                    title=item.title,
                    path=None,
                    derived_from=uri,
                    props=_frontmatter_props(dict(item.values), item.field.fields),
                    sensitivity_own=rank(item.field.sensitivity),
                    when_lo=item.when[0] if item.when else None,
                    when_hi=item.when[1] if item.when else None,
                    when_source=item.when[2] if item.when else None,
                ),
            )
    return items


def index_vault(
    vault: Path,
    schemas: dict[str, EntityType],
    store: GraphStore,
    *,
    changed_only: bool = False,
    paths: Collection[str] | None = None,
    reader: VaultReader | None = None,
) -> IndexStats:
    nodes_upserted = 0
    walked: set[str] = set()
    file_stamps: dict[str, tuple[int, int]] = {}

    discovered: list[tuple[str, dict[str, object], str, list[InlineItem], EntityType | None]] = []
    with store.transaction() if paths is not None else nullcontext():
        for stored in iter_stored(vault, schemas, paths, reader):
            entity, rel = stored.entity, stored.rel
            meta = entity.meta
            if meta is None:
                continue
            uri = meta.uri
            walked.add(uri)
            if stored.stamp is not None:
                file_stamps[rel] = stored.stamp
            type_ = entity.type
            fields = entity.fields
            title = fields.get("title")
            legal_name, aliases = _identity_keys(fields, schemas.get(type_))
            schema = schemas.get(type_)
            content_hash = meta.version
            existing = store.get_node(uri)
            unchanged = existing is not None and existing.content_hash == content_hash and existing.path == rel
            if unchanged and changed_only:
                continue
            if unchanged and existing is not None:
                store.sync_keys(replace(existing, title=str(title) if title else None, legal_name=legal_name, aliases=aliases))
            if not unchanged:
                store.upsert_node(_entity_node(stored, meta, schema, legal_name, aliases))
                nodes_upserted += 1
            for prop in _implicit_props(fields, schema):
                store.set_prop(uri, prop.key, prop.value, num=prop.num, t_lo=prop.t_lo, t_hi=prop.t_hi)
            items: list[InlineItem] = []
            if inline_fields(schema):
                items = _sweep_items(store, uri, schema, fields)
            discovered.append((uri, fields, entity.body, items, schema))

        if paths is None:
            _prune_unwalked(store, walked, schemas)
            store.keep_file_stamps(file_stamps)
        store.set_file_stamps(file_stamps)

        edges_upserted = _derive_edges(store, discovered)

    everything = paths is None
    edges_upserted += _bind_containment(store, schemas, everything=everything)
    store.bind_all_pending(link_scopes(schemas), everything=everything)
    store.derive_sensitivity(kind_levels(schemas), everything=everything)

    return IndexStats(nodes_upserted=nodes_upserted, edges_upserted=edges_upserted, walked=frozenset(walked), stamps=file_stamps)


def finish_full_walk(vault: Path, schemas: dict[str, EntityType], store: GraphStore, stats: Iterable[IndexStats]) -> None:
    walked: set[str] = set()
    stamps: dict[str, tuple[int, int]] = {}
    for one in stats:
        walked |= one.walked
        stamps.update(one.stamps)
    _prune_unwalked(store, walked, schemas, vault)
    store.keep_file_stamps(stamps)
    _bind_containment(store, schemas, everything=True)
    store.bind_all_pending(link_scopes(schemas), everything=True)
    store.derive_sensitivity(kind_levels(schemas), everything=True)


def kind_levels(schemas: Mapping[str, EntityType]) -> dict[str, int]:
    return {name: rank(schema.sensitivity) for name, schema in schemas.items() if schema.sensitivity is not None}


def link_scopes(schemas: Mapping[str, EntityType]) -> dict[tuple[str, str], frozenset[str]]:
    scopes: dict[tuple[str, str], frozenset[str]] = {}
    for schema in schemas.values():
        for spec in schema.fields:
            if spec.link_kinds is not None:
                scopes[schema.name, spec.name] = spec.link_kinds
            if spec.node_kind is not None:
                for sub in spec.fields or ():
                    if sub.link_kinds is not None:
                        scopes[spec.node_kind, sub.name] = sub.link_kinds
    return scopes


def _bind_containment(store: GraphStore, schemas: dict[str, EntityType], *, everything: bool) -> int:
    container_types = [name for name, schema in schemas.items() if schema.placement.is_container]
    nestable_types = [name for name, schema in schemas.items() if schema.placement.can_nest]
    if not container_types or not nestable_types:
        return 0
    pairs: list[tuple[str, str]] = []
    for uri, type_, rel in store.nodes_missing_containment(nestable_types, container_types, everything=everything):
        schema = schemas.get(type_)
        if schema is None:
            continue
        captures = schema.placement.match(rel)
        parent_path = (captures or {}).get("parent_path")
        if parent_path:
            pairs.append((uri, parent_path))
    return store.bind_containment(pairs, container_types)


def _index_edges_for(
    uri: str,
    fm: dict[str, object],
    body: str,
    items: list[InlineItem],
    schema: EntityType | None,
    *,
    store: GraphWrites,
) -> int:
    edges = 0
    for item in items:
        edges += index_item_edges(uri, item, store)

    fields: dict[str, FieldSpec] = {f.name: f for f in schema.fields} if schema is not None else {}
    for field_name, value in fm.items():
        if value is None:
            continue
        spec = fields.get(field_name)
        if spec is not None and spec.node_kind is not None:
            continue
        if spec is not None and spec.link_target is not None:
            for _name, link in link_values([spec], fm):
                emit_link(store, uri, field_name, link)
                edges += 1
            continue
        if spec is not None and spec.inherited:
            continue
        for ref_text in _coerce_ref_strings(value):
            anchor = wikilink_anchor(ref_text)
            if anchor is None:
                continue
            emit_ref(store, uri, REFERENCES, anchor, origin="wikilink")
            edges += 1

    for link in Markdown(body).wikilinks:
        emit_ref(store, uri, MENTION, link.anchor, origin="wikilink", source_span=str(link.span[0]))
        edges += 1

    return edges


_PROP_SKIP_FIELDS = NODE_FIELD_COLUMNS | {"unmatched_speakers", ATTACHMENT_SHA}


def prop_text(value: object) -> str | None:
    if isinstance(value, Link):
        value = value.stored
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        if value.utcoffset() == timedelta(0):
            return format_timestamp(value)
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (str, int, float)):
        return str(value).strip() or None
    return None


_STAMPS: frozenset[str] = frozenset({"created", "updated"})


def typed_prop(key: str, value: object, spec: FieldSpec | None) -> Prop | None:
    text = prop_text(value)
    if text is None:
        return None
    if key in _STAMPS or (spec is not None and spec.type == "datetime"):
        span = interval(value)
        return Prop(key, text, t_lo=span[0], t_hi=span[1]) if span else Prop(key, text)
    if spec is not None and spec.type in {"int", "float"} and not isinstance(value, bool):
        try:
            return Prop(key, text, num=float(text))
        except ValueError:
            return Prop(key, text)
    order = spec.enum_order if spec is not None else None
    if order is not None and text in order:
        return Prop(key, text, num=float(order.index(text)))
    return Prop(key, text)


def _frontmatter_props(fm: dict[str, object], fields: Sequence[FieldSpec] | None = None) -> tuple[Prop, ...]:
    specs = {f.name: f for f in fields or ()}
    props: list[Prop] = []
    for key, value in fm.items():
        if key in _PROP_SKIP_FIELDS or value is None:
            continue
        items: list[object] = list(value) if isinstance(value, list) else [value]
        for item in items:
            prop = typed_prop(key, item, specs.get(key))
            if prop is not None:
                props.append(prop)
    return tuple(props)


def _implicit_props(fm: dict[str, object], schema: EntityType | None) -> list[Prop]:
    if schema is None:
        return []
    effective, defaulted = effective_fields(fm, schema)
    specs = {f.name: f for f in schema.fields}
    props = [prop for name in defaulted if (prop := typed_prop(name, effective[name], specs[name])) is not None]
    if schema.speaker_fields:
        props.append(Prop("unmatched_speakers", "true" if schema.unmatched_speakers(fm) else "false"))
    return props


def domain_time(fm: Mapping[str, object], schema: EntityType | None, created: object) -> tuple[datetime, datetime, str] | None:
    for name in schema.time_fields if schema is not None else ():
        span = interval(fm.get(name))
        if span is not None:
            return span[0], span[1], name
    span = interval(created)
    return (span[0], span[1], "created") if span else None


def _coerce_ref_strings(value: object) -> list[str]:
    out: list[str] = []
    if isinstance(value, str):
        if value.startswith("kay://"):
            out.append(value.rsplit("/", 1)[-1])
        elif value:
            out.append(value)
    elif isinstance(value, dict):
        for key in ("id", "uri"):
            v = value.get(key)
            if isinstance(v, str) and v:
                out.append(v.rsplit("/", 1)[-1] if v.startswith("kay://") else v)
    elif isinstance(value, list):
        for item in cast("Sequence[object]", value):
            out.extend(_coerce_ref_strings(item))
    return out


__all__ = ["IndexStats", "finish_full_walk", "ids_written_twice", "index_vault", "type_mismatches"]
