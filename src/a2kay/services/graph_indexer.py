"""GraphIndexer — vault scanner that populates the GraphStore.

Walks the vault, parses each `.md` file's frontmatter + body, and emits:

- one node row per entity (resolved via ``file_pattern`` → type, id, title)
- one edge row per outgoing reference. A frontmatter field value becomes an edge
  in the cases below and no other (generic-edge-extraction D-A, ADR 0038):
  - ``edge_type='contained_in'`` from child → parent, derived from the file's
    own path (the ``parent_path`` capture of its ``file_pattern`` match) —
    never from a frontmatter field.
  - **Explicit wikilink** — the value (or any list element) of a field that is not a
    link field is authored as ``[[…]]``: ``edge_type='references'``,
    ``origin='wikilink'``; while it waits for a target it is reported by ``broken_refs``.
  - A bare value outside a link field is never an edge — only a ``node_prop`` (see
    ``_frontmatter_props``).
  - **Declared link field** (ADR 0038) — the field is declared ``link[…]`` or
    ``list[link[…]]``. ``edge_type`` is the field name; a ``[[x]]`` value is
    ``origin='wikilink'``, a bare one ``origin='frontmatter_ref'``.
  - **Inline items** — each item of a ``list[<inline kind>]`` field is a node owned by
    the entity, with an owner → item edge named after the field and its own link
    fields as edges (``graph_inline_index``).
  - **Body mention** — a ``[[…]]`` written in the document body, outside code.
    ``edge_type='mention'``, because prose naming something is a weaker claim
    than a declared relation and the storage says so. ``origin`` still says
    ``wikilink``: it names how the edge was made, an axis a frontmatter ref shares,
    which is why ``wikilink`` is not an ``edge_type``.

Every written reference is emitted waiting for a target and keyed by what it names
(``core.uri.resolution_key``); ``GraphStore.bind_all_pending`` binds them after the
walk, scoped by :func:`link_scopes` (edge-lifecycle).

Two-pass scan keeps things simple: pass 1 creates all nodes, pass 2 resolves
edges against the now-populated node table. Idempotent: re-running over an
unchanged vault produces no net change.

The indexer is intentionally a function family (not a class) — it has no
state beyond the schemas dict and the GraphStore it writes to.
"""

from __future__ import annotations

import logging
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

from any_markdown import Markdown
from lean_wire import is_empty
from partial_time import interval

from a2kay.core.coerce import opt_str, str_seq
from a2kay.core.entity import format_timestamp, server_owned_frontmatter
from a2kay.core.fingerprint import create_fingerprint
from a2kay.core.link import Link
from a2kay.core.schema import effective_fields
from a2kay.core.sensitivity import FULL, rank
from a2kay.services.content_checks import body_digest
from a2kay.services.files.identity import type_of
from a2kay.services.files.walk import iter_stored, read_entity
from a2kay.services.graph_edge_rules import emit_ref, wikilink_anchor
from a2kay.services.graph_inline_index import (
    InlineItem,
    action_item_rows,
    emit_link,
    index_item_edges,
    inline_fields,
    inline_items,
    link_values,
)
from a2kay.services.graph_store import MENTION, REFERENCES, GraphStore, GraphWrites, Node, Prop
from a2kay.services.graph_store_schema import NODE_FIELD_COLUMNS

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
    from pathlib import Path

    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.services.files.walk import VaultReader

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class IndexStats:
    nodes_upserted: int
    edges_upserted: int
    #: The uris of the entities the walk met, and the stamps of the files it read: what a walk of the
    #: whole vault, made in batches, hands to :func:`finish_full_walk`.
    walked: frozenset[str] = frozenset()
    stamps: Mapping[str, tuple[int, int]] = field(default_factory=dict)


def ids_written_twice(
    nodes: Iterable[Node],
    schema_for: Callable[[str], EntityType | None],
) -> list[tuple[Node, str, str]]:
    """Nodes whose frontmatter ``id`` repeats the id their name already carries.

    Returns ``(node, frontmatter_id, path_id)`` triples. ADR 0036 writes an id once:
    in the name when the kind's pattern has an ``{id}`` slot. A frontmatter copy is the
    defect whether it agrees or not, since two copies of one value drift; the caller
    says which disagree. Identity is the name's id (ADR 0032), so ``node.id`` already
    holds the resolved answer and ``declared_id`` holds what the file said.

    Opens no file: indexing recorded ``declared_id`` (a2kay-641.7).
    """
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
    """Nodes whose declared frontmatter ``type`` disagrees with their path-inferred type.

    Returns ``(node, frontmatter_type, path_type)`` triples (okf-type-rename). The
    path stays authoritative: the declared ``type:`` is an OKF-readable mirror, so a
    disagreement is a ``type_mismatch`` finding flagged for cleanup (the path wins).

    ``declared_type`` is what the file said, recorded at index time. The path-inferred
    type is recomputed here from the path ALONE — an empty mapping, not the node's
    frontmatter — because :func:`type_of` trusts a declared ``type`` first, and
    feeding a stale declaration back in would let it identify onto its own value. That
    empty mapping is also why this needs no file: ``type_of`` reads no other key.

    Absent ``type:`` is **not** a mismatch (the path is authoritative; a hand-authored
    file simply has not declared its type). Mirrors :func:`ids_written_twice`.
    """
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


def _declared(value: Any) -> str | None:
    """A frontmatter field's own spelling, as stored beside the resolved value.

    ``None`` when the file declared nothing — one notion of absence, so a mismatch check
    can tell "no declaration" from "a declaration that happens to be empty text".
    """
    return None if is_empty(value) else str(value)


def _identity_keys(fm: dict[str, Any], schema: EntityType | None) -> tuple[str | None, tuple[str, ...]]:
    """The kernel-identity resolution keys: ``legal_name`` + ``aliases``, and the entity's handle.

    Read by presence, so they work on any kind that happens to carry them. A handle
    (``ADR 0007``) is a name the entity answers to under its parent (ADR 0050).
    """
    handle = schema.handle_label(fm.get("handle")) if schema is not None else None
    return opt_str(fm.get("legal_name")), (*str_seq(fm.get("aliases")), *([handle] if handle else []))


def _prune_unwalked(store: GraphStore, walked: set[str], schemas: Mapping[str, EntityType], vault: Path | None = None) -> None:
    """Drop every node a whole-vault walk shows is stale (a2kay-0xf).

    A file-backed node the walk did not meet: its file is gone, or now answers to another
    address. A derived (inline-item) node whose owner is gone, or whose owner's kind no
    longer declares inline items — the walk sweeps an owner's items only for a kind that
    has them, so the items a kind stopped declaring (v2 dropped `statements`) were never
    swept. Without this a full reindex only upserted: links to a deleted entity kept
    resolving and doctor reported none of them broken. Runs before binding, so those
    links wait again.

    ``vault`` is given by a walk made in batches, where a write can land between the listing and
    the end: a node whose file is there and still answers to the node's address is kept.
    """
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


def _derive_edges(store: GraphStore, discovered: Sequence[tuple[str, dict[str, Any], str, list[InlineItem], EntityType | None]]) -> int:
    """Each discovered entity's outgoing edges, re-derived: the old ones dropped and the new ones emitted as one step.

    Deleting and re-emitting on autocommit meant a crash between them committed the DELETE by itself: the
    entity was left with ZERO outgoing edges, and nothing ever noticed, because the next `changed_only`
    pass reads an unchanged content hash and skips the file forever. The caller holds the transaction
    that makes this part of the whole call; a walk of the whole vault has none, and each entity is a unit of its
    own there, so a redo after a crash costs one entity.
    """
    edges_upserted = 0
    for uri, fm, body, items, schema in discovered:
        with store.transaction():
            store.delete_edges_from(uri)
            edges_upserted += _index_edges_for(uri, fm, body, items, schema, store=store)
    return edges_upserted


def index_vault(
    vault: Path,
    schemas: dict[str, EntityType],
    store: GraphStore,
    *,
    changed_only: bool = False,
    paths: Collection[str] | None = None,
    reader: VaultReader | None = None,
) -> IndexStats:
    """Two-pass index of ``vault`` into ``store``.

    Idempotent: running twice over an unchanged vault produces identical state.
    Stale edges are dropped per-entity before re-adding.

    ``changed_only`` (incremental-reindex) is the per-write hot path: an entity whose
    content+path are byte-identical to what is already indexed keeps a current node AND
    current edges, so it is skipped entirely rather than having its edges re-derived.
    That per-write O(vault) edge churn is what made every single write scale with the
    whole vault and tripped DuckDB ART-index corruption during the bulk migration. Any
    inbound *pending* edge that now resolves to a just-changed entity is promoted after
    pass 2, so cross-entity links still bind. ``changed_only=False`` (the default, used
    by full reindex / reconcile / recovery) re-derives every entity's edges as before.

    A walk of the whole vault (no ``paths``) also drops the nodes of files it did not
    meet, so it leaves the graph the vault describes, not a superset of it.
    """
    nodes_upserted = 0
    walked: set[str] = set()
    # Recorded for every file met, unchanged ones too, after the walk: a run that stops
    # half-way leaves the old stamps, which only cost the next start a parse.
    file_stamps: dict[str, tuple[int, int]] = {}

    discovered: list[tuple[str, dict[str, Any], str, list[InlineItem], EntityType | None]] = []
    # Which entity each file is, and reading it totally, is the file storage's job
    # (ADR 0036): an unreadable file or one no kind places costs only itself.
    # Nodes and edges of the call go in as ONE unit, or not at all. A statement of its own each was a
    # commit of its own, and a container moved with 500 children spent most of its time committing; and a
    # call that stopped half-way used to leave nodes with their new content hash and the old edges, which
    # `changed_only` never revisits. Rolled back whole, the next pass sees the old hash and redoes it. A walk of
    # the whole vault is not one call but twenty thousand files, so it keeps a statement's commit as before.
    with store.transaction() if paths is not None else nullcontext():
        for stored in iter_stored(vault, schemas, paths, reader):
            entity, rel = stored.entity, stored.rel
            meta = entity.meta
            if meta is None:  # a parsed entity always has meta; nothing unwritten is walked
                continue
            uri = meta.uri
            walked.add(uri)
            if stored.stamp is not None:
                file_stamps[rel] = stored.stamp
            type_, id_ = entity.type, entity.id
            fields = entity.fields
            title = fields.get("title")
            # The projection queue column (ADR 0054): an attachment still waits for its projection.
            projection_pending = any(a.projection is not None and a.projection.status == "pending" for a in meta.attachments)
            legal_name, aliases = _identity_keys(fields, schemas.get(type_))
            schema = schemas.get(type_)
            content_hash = meta.version
            # Content-hash short-circuit (perf + a DuckDB ART-index-corruption mitigation,
            # observed 2026-07-09 during the K→a2kay bulk migration): the owner-level
            # upsert_node does a full DELETE+INSERT cycle against node_prop for *every*
            # frontmatter field, unconditionally, on *every* write — with a large vault
            # that alone is enough index churn per single-entity write to trip a DuckDB
            # "failed to delete all rows from index" corruption. A file whose content is
            # byte-identical to what's already indexed has nothing to gain from redoing
            # that (by far the largest) part of the churn — skip it. Inline-item
            # indexing stays unconditional below: it's owner-scoped (a handful of rows,
            # not the whole vault) and pass 2's edge processing always re-derives every
            # item's edges, so skipping the items here would just leave pass 2
            # re-inserting duplicate edges against stale item nodes.
            existing = store.get_node(uri)
            # Path must match too, not just content: a slug/filename rename leaves the
            # frontmatter+body (and so content_hash) untouched but must still update the
            # stored path, or a future read/resolve keeps pointing at the old location.
            unchanged = existing is not None and existing.content_hash == content_hash and existing.path == rel
            # Hot-path skip (incremental-reindex): on a per-write reindex an unchanged
            # entity already has a current node and current edges, so skip all of pass 1
            # (upsert, defaults, inline items) AND pass 2 (edge re-derivation) for
            # it. Inbound pending edges that now resolve to a changed entity are promoted
            # after pass 2. Full reindex leaves this off and re-derives everything.
            if unchanged and changed_only:
                continue
            if unchanged and existing is not None:
                # The file did not change but the rule that names it may have: a full walk brings its keys current.
                store.sync_keys(replace(existing, title=str(title) if title else None, legal_name=legal_name, aliases=aliases))
            if not unchanged:
                stamps = server_owned_frontmatter(entity)
                when = domain_time(fields, schema, stamps.get("created"))
                store.upsert_node(
                    Node(
                        uri=uri,
                        type=type_,
                        id=id_,
                        title=str(title) if title else None,
                        path=rel,
                        content_hash=content_hash,
                        projection_pending=projection_pending,
                        legal_name=legal_name,
                        aliases=aliases,
                        props=(
                            *_frontmatter_props({**fields, **stamps}, schema.fields if schema is not None else None),
                            *((ATTACHMENT_SHA, a.sha256) for a in meta.attachments if a.sha256),
                        ),
                        # What the file itself said, beside the resolved answers above. The
                        # path wins for both (ADR 0032, okf-type-rename); keeping the
                        # declared spelling is what lets `validate_vault` report the
                        # disagreement without re-parsing the file it just parsed.
                        declared_id=stored.declared_id,
                        declared_type=stored.declared_type,
                        when_lo=when[0] if when else None,
                        when_hi=when[1] if when else None,
                        when_source=when[2] if when else None,
                        create_fp=create_fingerprint(
                            type_,
                            f"{entity.parent.type}/{entity.parent.id}" if entity.parent is not None else None,
                            fields,
                            entity.body,
                            [a.sha256 for a in meta.attachments if a.sha256],
                        ),
                        body_digest=body_digest(entity.body),
                        # The entity's own mark; its kind's default and its container's level
                        # are added by the derive pass below (entity-sensitivity D3).
                        sensitivity_own=rank(opt_str(fields.get("sensitivity"))),
                    ),
                )
                nodes_upserted += 1
            # Full walks refresh implicit properties even when only the kind's declaration changed.
            for prop in _implicit_props(fields, schema):
                store.set_prop(uri, prop.key, prop.value, num=prop.num, t_lo=prop.t_lo, t_hi=prop.t_hi)
            # Inline items (ADR 0038): only kinds with a `list[<inline kind>]` field own
            # derived nodes. Sweep the prior projection first (owner-scoped), so an edited or
            # removed item leaves no orphan, then upsert one fileless node per item.
            items: list[InlineItem] = []
            if inline_fields(schema):
                # Sweep-then-emit is only safe as one unit. On autocommit the DELETE landed
                # alone, so a failure before the upserts left the owner with no item nodes
                # at all — and `changed_only` never revisits it, because the content hash is
                # unchanged. See the pass 2 comment below.
                with store.transaction():
                    store.delete_derived_from(uri)
                    items = inline_items(uri, schema, fields)
                    items += action_item_rows(
                        uri, schema, fields, entity.body, domain_time(fields, schema, server_owned_frontmatter(entity).get("created"))
                    )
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
                                # An item of a field declared sensitive is at least that level.
                                sensitivity_own=rank(item.field.sensitivity),
                                when_lo=item.when[0] if item.when else None,
                                when_hi=item.when[1] if item.when else None,
                                when_source=item.when[2] if item.when else None,
                            ),
                        )
            discovered.append((uri, fields, entity.body, items, schema))

        if paths is None:
            _prune_unwalked(store, walked, schemas)
            store.keep_file_stamps(file_stamps)
        store.set_file_stamps(file_stamps)

        edges_upserted = _derive_edges(store, discovered)

    # --- bind, once, after the walk -----------------------------------------
    # Extraction above emitted every reference pending, keyed on the text as authored,
    # and read nothing about any other entity. Everything that needs the rest of the
    # graph happens here, in this order: containment (a path lookup), then link
    # resolution.
    #
    # This also replaces two full pending scans per write, each running `resolve` per
    # ROW: one here after pass 2, and a second sweep over `broken_refs` in the entity
    # router. `bind_all_pending` resolves per distinct TEXT and binds in one statement.
    # Measured, and it is NOT why this was worth doing: per-write cost is unchanged
    # (~2.6 s median at 2,500 notes, both before and after). Those scans ran over a few
    # hundred pending rows, which is nothing beside reading 2,500 files — the walk is
    # the cost, and `a2kay-bwn` is the issue about the walk.
    #
    # Each step costs what this pass changed, not the graph (a2kay-1mdi): the store records
    # which inputs moved. A walk of the whole vault re-derives everything anyway, and has
    # them look at everything.
    everything = paths is None
    edges_upserted += _bind_containment(store, schemas, everything=everything)
    store.bind_all_pending(link_scopes(schemas), everything=everything)
    # Containment is bound: every effective level can be derived (entity-sensitivity D3).
    store.derive_sensitivity(kind_levels(schemas), everything=everything)

    return IndexStats(nodes_upserted=nodes_upserted, edges_upserted=edges_upserted, walked=frozenset(walked), stamps=file_stamps)


def finish_full_walk(vault: Path, schemas: dict[str, EntityType], store: GraphStore, stats: Iterable[IndexStats]) -> None:
    """What :func:`index_vault` does after a walk of the whole vault, for a walk made in batches.

    ``stats`` are the batches' results (each ``index_vault(..., paths=batch)``). Drops the nodes no
    batch met, then binds, with every step looking at everything. A node a batch did not meet whose
    file is still there under the same address was written after the listing was taken (an agent's
    write between batches), and stays.
    """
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
    """Each kind's declared default sensitivity, as a rank; kinds without one are left out."""
    return {name: rank(schema.sensitivity) for name, schema in schemas.items() if schema.sensitivity is not None}


def link_scopes(schemas: Mapping[str, EntityType]) -> dict[tuple[str, str], frozenset[str]]:
    """``(source kind, edge_type)`` → the kinds that link may bind to (edge-lifecycle).

    From the ontology: a ``link[org]`` field, the same field inside an inline kind's
    items, and a relation naming a target type. ``link[any]``, a body mention and an
    undeclared field have no entry, so they look in every kind.
    """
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
    """Bind ``contained_in`` for every node that still lacks it and could now have it.

    Asked beyond the entities just walked (the store adds the folder of each container
    just upserted), and that is the fix rather than a convenience: a child is indexed once and then skipped by the
    content-hash check, so the moment its parent appears is precisely a moment the
    child is not being walked. Driving this off the walk left the child unbound
    forever, and a full rebuild disagreed with an incremental one.

    Normally the candidate list is empty, or holds only the nodes that genuinely have
    no container (a top-level project, a loose note) — those cost one reverse-match
    each and bind nothing.
    """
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
    fm: dict[str, Any],
    body: str,
    items: list[InlineItem],
    schema: EntityType | None,
    *,
    store: GraphWrites,
) -> int:
    """Emit one entity's edges. Returns how many were emitted.

    A pure function of THIS entity's file: it reads nothing about any other entity,
    and every reference goes out pending, keyed on the text as authored.
    ``index_vault`` binds them once after the walk. That is what makes an incremental
    pass equal a full rebuild — resolving here made a unit's output depend on which
    units had already been walked.

    The edge rule: a frontmatter value becomes an edge when its field is a declared
    link field (ADR 0038; ``edge_type`` = the field name), or when it is authored as an
    explicit ``[[wikilink]]`` in another field (``edge_type`` = ``references``).
    Everything else — a bare value outside a link field — is never an edge; it is still
    projected as a ``node_prop`` by ``_frontmatter_props``. An inline-kind field's items are indexed by
    ``graph_inline_index``, never read here as refs.
    """
    edges = 0
    for item in items:
        edges += index_item_edges(uri, item, store)

    fields: dict[str, FieldSpec] = {f.name: f for f in schema.fields} if schema is not None else {}
    for field_name, value in fm.items():
        if value is None:
            continue
        spec = fields.get(field_name)
        if spec is not None and spec.node_kind is not None:
            continue  # items are nodes, indexed above
        if spec is not None and spec.link_target is not None:
            # Declared or inherited from `base` (`about`, `related`, `derived_from`): an edge.
            for _name, link in link_values([spec], fm):
                emit_link(store, uri, field_name, link)
                edges += 1
            continue
        if spec is not None and spec.inherited:
            continue  # `extra` is free-form data and `aliases` names, never an edge
        for ref_text in _coerce_ref_strings(value):
            anchor = wikilink_anchor(ref_text)
            if anchor is None:
                continue  # a bare value outside a link field: a node_prop only, never an edge
            emit_ref(store, uri, REFERENCES, anchor, origin="wikilink")
            edges += 1

    for link in Markdown(body).wikilinks:
        emit_ref(store, uri, MENTION, link.anchor, origin="wikilink", source_span=str(link.span[0]))
        edges += 1

    return edges


# Frontmatter fields NOT projected into node_prop (generic-node-properties D3): the
# structural fields already held as node columns. An inline-kind field's items are
# nested objects, which the projection skips; each item is a node with its own props.
_PROP_SKIP_FIELDS = NODE_FIELD_COLUMNS | {"unmatched_speakers"}

#: The property key under which each attachment's sha256 is indexed, so a create can find the entity
#: that already holds the same bytes (a2kay-wl94.17).
ATTACHMENT_SHA = "attachment_sha256"


def prop_text(value: object) -> str | None:
    """A frontmatter scalar as the prop store's text, or ``None`` when it is not a scalar.

    One spelling per value, whatever YAML handed in: a bool as YAML writes it
    (``true``/``false``), an unquoted date as ``YYYY-MM-DD``, a UTC timestamp in the
    form a2kay writes ``created``/``updated`` in, any other timestamp as ISO 8601. A
    date is not a ``str``, so before this an unquoted ``due: 2026-09-01`` was dropped
    and no ``where`` could find it.
    """
    if isinstance(value, Link):
        value = value.stored  # the spelling the file holds, as before links were values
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


#: The store's own stamps are times whatever the ontology says (it declares neither).
_STAMPS: frozenset[str] = frozenset({"created", "updated"})


def typed_prop(key: str, value: object, spec: FieldSpec | None) -> Prop | None:
    """One property row, typed by the field's DECLARATION rather than by what YAML produced.

    A quoted ``'2026-07-01'`` in a ``datetime`` field is a time; an unquoted date in a
    ``string`` or undeclared field stays its ISO text (02-time-and-order §5.1). An ``int``
    field carries its number, an ordered enum its rank, so a range can compare them.
    ``None`` when ``value`` is not a scalar.
    """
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


def _frontmatter_props(fm: dict[str, Any], fields: Sequence[FieldSpec] | None = None) -> tuple[Prop, ...]:
    """Project a node's scalar/list-of-scalar frontmatter into typed prop rows.

    Skips structural fields, ``None``/empty values, and nested objects. A list field is
    expanded to one row per scalar element, so a membership filter
    (``where={tags: "x"}``) matches. Each row's text is :func:`prop_text`'s; its typed
    columns come from ``fields`` (the kind's declarations), see :func:`typed_prop`.
    """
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


def _implicit_props(fm: dict[str, Any], schema: EntityType | None) -> list[Prop]:
    """Typed rows not authored in the file: declared defaults and the speaker attribution queue."""
    if schema is None:
        return []
    effective, defaulted = effective_fields(fm, schema)
    specs = {f.name: f for f in schema.fields}
    props = [prop for name in defaulted if (prop := typed_prop(name, effective[name], specs[name])) is not None]
    if schema.speaker_fields:
        props.append(Prop("unmatched_speakers", "true" if schema.unmatched_speakers(fm) else "false"))
    return props


def domain_time(fm: Mapping[str, Any], schema: EntityType | None, created: object) -> tuple[datetime, datetime, str] | None:
    """The node's ``when``: the span of its kind's first non-empty ``time:`` field, else of
    ``created``, with the name of the one that won (02-time-and-order §5.1)."""
    for name in schema.time_fields if schema is not None else ():
        span = interval(fm.get(name))
        if span is not None:
            return span[0], span[1], name
    span = interval(created)
    return (span[0], span[1], "created") if span else None


def _coerce_ref_strings(value: Any) -> list[str]:
    """Extract entity-ref-like strings from a frontmatter field value.

    Accepts strings, dicts with ``id`` or ``uri``, and lists thereof. Anything
    else is ignored.
    """
    out: list[str] = []
    if isinstance(value, str):
        if value.startswith("kay://"):
            out.append(value.rsplit("/", 1)[-1])  # extract last segment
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
