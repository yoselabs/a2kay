"""GraphIndexer — vault scanner that populates the GraphStore.

Walks the vault, parses each `.md` file's frontmatter + body, and emits:

- one node row per entity (resolved via ``file_pattern`` → type, id, title)
- one edge row per outgoing reference. A frontmatter field value becomes an edge
  in exactly two cases (generic-edge-extraction D-A) — no other:
  - ``edge_type='contained_in'`` from child → parent, derived from the file's
    own path (the ``parent_path`` capture of its ``file_pattern`` match) —
    never from a frontmatter field.
  - **Explicit wikilink** — the value (or any list element) is authored as
    ``[[…]]``. ``edge_type`` is the field's declared relation name when the
    field matches one of the kind's declared relations, else ``references``.
    Resolved → ``origin='wikilink'``; unresolved → ``origin='pending'``,
    ``authored='wikilink'`` (reported by ``broken_refs``).
  - **Declared-relation bare value** — the field name matches a relation the
    kind declares (``allowed_relations``/``required_relations``) and the value
    is a bare id/name string. ``edge_type`` is that relation's name. Resolved
    → ``origin='frontmatter_ref'``; unresolved → ``origin='pending'``,
    ``authored='ref'`` (promotes on target creation, never reported as broken).
  - A bare value in a field that is **neither** a declared relation **nor** an
    explicit wikilink is never an edge — only a ``node_prop`` (see
    ``_frontmatter_props``).
  - Statement sub-fields (``link``/``evidence``/``attributed_to``) follow the
    same wikilink-only rule via ``STATEMENT_RELATIONS`` (D-B).
  - **Body mention** — a ``[[…]]`` written in the document body, outside code.
    ``edge_type='mention'``, because prose naming something is a weaker claim
    than a declared relation and the storage says so. ``origin``/``authored``
    still carry ``wikilink``: those name how the reference was SPELLED, an axis
    a frontmatter ref shares, which is why ``wikilink`` is not an ``edge_type``.

Two-pass scan keeps things simple: pass 1 creates all nodes, pass 2 resolves
edges against the now-populated node table. Idempotent: re-running over an
unchanged vault produces no net change.

The indexer is intentionally a function family (not a class) — it has no
state beyond the schemas dict and the GraphStore it writes to.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from any_markdown import Markdown
from lean_wire import is_empty

from a2kay.core import file_pattern as fp
from a2kay.core import frontmatter_io, vault_paths, version
from a2kay.core.basis import KNOWN_STRENGTHS
from a2kay.core.coerce import opt_str, str_seq
from a2kay.core.uri import STATEMENT_TYPE, EntityURI, canonical_id
from a2kay.services.graph_edge_rules import emit_relation_edge, wikilink_anchor
from a2kay.services.graph_statement_index import StatementSpec, derive_statement_basis, index_statement_edges, statement_specs
from a2kay.services.graph_store import Edge, GraphStore, Node
from a2kay.services.graph_store_schema import NODE_FIELD_COLUMNS

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Sequence
    from pathlib import Path

    from a2kay.core.schema import EntityType, RelationSpec

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class IndexStats:
    nodes_upserted: int
    edges_upserted: int
    pending_edges: int


# Path→type identification lives in ``core/file_pattern`` (the single source of
# truth for entity paths) so the indexer, the search index, and the validation
# sync-gate cannot drift. Re-exported here under its historical name.
_identify_type = fp.identify_type


def _entity_uri(type_: str, id_: str) -> str:
    return str(EntityURI(type=type_, id=id_))


def _iter_md_files(vault: Path, paths: Collection[str] | None = None) -> Iterable[Path]:
    """Every indexable `.md` under ``vault`` — or only ``paths`` when the caller knows.

    ``paths`` are vault-relative. A caller that just wrote a file knows exactly which
    one changed, and walking the whole vault to rediscover that is O(vault) disk reads
    and frontmatter parses per O(1) edit. Every exclusion below still applies, so a
    caller cannot smuggle an `Archive/` file or a distilled overlay into the index by
    naming it.
    """
    candidates = (vault / rel for rel in sorted(paths)) if paths is not None else vault.rglob("*.md")
    for path in candidates:
        if not path.is_file():
            continue
        # One predicate, stated in `core/vault_paths`: markdown, not a derived overlay
        # (ADR 0016), not a2kay's own config tree, not retained-but-excluded `Archive/`
        # (vault-layout D7). Four other modules ask the same question; they used to each
        # answer it their own way, which is how the three rules drifted apart.
        if vault_paths.is_indexable(path.relative_to(vault)):
            yield path


def iter_indexable(vault: Path) -> Iterable[Path]:
    """Public alias for the shared vault walk (graph + search build the same set)."""
    return _iter_md_files(vault)


def _id_for(captures: dict[str, str], fm: dict[str, Any], path: Path) -> str:
    """Derive the entity id for graph indexing.

    Preference order (ADR 0032 — the **folder/path id is authoritative**):
    1. ``id`` capture from the file_pattern (the folder/name)
    2. ``id`` frontmatter field
    3. ``slug`` capture
    4. file stem

    Path-first: the folder name (``074-Gekko Capital``) is the clean, human-navigated
    source of truth in practice; the frontmatter ``id`` is a secondary, re-syncable
    field that can drift. A slug rename keeps the ``{id}`` prefix, so identity (and
    id-anchored links) survive the common edit; only a deliberate renumber changes
    identity (which it should). When the file_pattern captures no ``{id}`` (a type
    keyed by slug/path only), identity falls through to the frontmatter id, then the
    slug. A folder-vs-frontmatter disagreement is surfaced by :func:`id_mismatches`
    (validate_vault) — the folder wins, the frontmatter is flagged for cleanup.

    The chosen source is canonicalized (:func:`canonical_id`): a numeric id keys on
    its unpadded integer form, so a folder ``085-x`` and ``id: 85`` are one identity.
    """
    for source in (captures.get("id"), fm.get("id"), captures.get("slug")):
        if not is_empty(source):
            return canonical_id(source)
    return canonical_id(path.stem)


def id_mismatches(
    nodes: Iterable[Node],
    schema_for: Callable[[str], EntityType | None],
) -> list[tuple[Node, str, str]]:
    """Nodes whose declared frontmatter ``id`` disagrees with their folder/path id.

    Returns ``(node, frontmatter_id, path_id)`` triples. Identity is the **folder/path**
    id (ADR 0032), so ``node.id`` already holds the resolved answer and ``declared_id``
    holds what the file said — indexing parsed both. ``schema_for`` maps a type name to
    its schema (``None`` → skip).

    Opens no file. It used to re-read every indexed node to recover ``declared_id``,
    which is a second parse of what extraction already had, O(vault) disk reads per
    ``validate_vault`` call (a2kay-641.7).

    Comparison is on the canonical id form, so a padding-only difference
    (``85`` vs ``085``) is **not** a mismatch — only a genuine number drift
    (``42`` in folder ``052``) or a non-standard format (``P095`` vs ``095``) is.
    The folder wins; the frontmatter id is flagged for cleanup.
    """
    out: list[tuple[Node, str, str]] = []
    for node in nodes:
        schema = schema_for(node.type)
        if schema is None or not node.path or is_empty(node.declared_id):
            continue
        captures = fp.reverse_match(schema.file_pattern, node.path)
        if captures is None:
            continue
        path_id = captures.get("id")
        if not path_id:
            continue
        declared = str(node.declared_id)
        if canonical_id(declared) != canonical_id(path_id):
            out.append((node, declared, path_id))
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
    frontmatter — because :func:`fp.identify_type` trusts a declared ``type`` first, and
    feeding a stale declaration back in would let it identify onto its own value. That
    empty mapping is also why this needs no file: ``identify_type`` reads no other key.

    Absent ``type:`` is **not** a mismatch (the path is authoritative; a hand-authored
    file simply has not declared its type). Mirrors :func:`id_mismatches`.
    """
    out: list[tuple[Node, str, str]] = []
    for node in nodes:
        if not node.path or is_empty(node.declared_type):
            continue
        identified = fp.identify_type(node.path, {}, schemas)
        if identified is None:
            continue
        path_type = identified[0]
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


def _identity_keys(fm: dict[str, Any]) -> tuple[str | None, tuple[str, ...]]:
    """The kernel-identity resolution keys: ``legal_name`` + ``aliases``.

    Read by presence, so they work on any kind that happens to carry them.
    """
    return opt_str(fm.get("legal_name")), str_seq(fm.get("aliases"))


def index_vault(
    vault: Path,
    schemas: dict[str, EntityType],
    store: GraphStore,
    *,
    changed_only: bool = False,
    paths: Collection[str] | None = None,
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
    """
    nodes_upserted = 0

    discovered: list[tuple[str, dict[str, str], dict[str, Any], str, list[StatementSpec], dict[str, RelationSpec]]] = []
    for path in _iter_md_files(vault, paths):
        rel = str(path.relative_to(vault))
        try:
            doc = frontmatter_io.read(path)
        except (ValueError, OSError):
            # Real vaults contain non-conforming YAML (Obsidian field templates,
            # legacy headers, partial edits). Skipping is the spec'd posture:
            # un-frontmattered files are warned-not-blocked per validate_vault.
            # Logged at debug so "why is my file not indexed?" is answerable.
            #
            # ValueError covers both families that legitimately occur: a
            # FrontmatterError (a ValueError) from an unparseable document, and a
            # UnicodeDecodeError (also a ValueError) from a binary file wearing an
            # .md name. It was `except Exception` only because malformed YAML had
            # no typed error to catch until a2kay-wtj — anything outside these two
            # is a bug in the indexer and must surface rather than lose a file.
            log.debug("index skipped %s", path, exc_info=True)
            continue
        ident = _identify_type(rel, doc.frontmatter, schemas)
        if ident is None:
            continue
        type_, captures = ident
        id_ = _id_for(captures, doc.frontmatter, path)
        uri = _entity_uri(type_, id_)
        title = doc.frontmatter.get("title")
        # Project the frontmatter projection_status into the node row (attachment-
        # projection D-2): the files-canonical status becomes the queryable queue
        # column. Absent → NULL (not projecting).
        projection_status = opt_str(doc.frontmatter.get("projection_status"))
        legal_name, aliases = _identity_keys(doc.frontmatter)
        schema = schemas.get(type_)
        content_hash = version.compute_version(doc)
        # Content-hash short-circuit (perf + a DuckDB ART-index-corruption mitigation,
        # observed 2026-07-09 during the K→a2kay bulk migration): the owner-level
        # upsert_node does a full DELETE+INSERT cycle against node_prop for *every*
        # frontmatter field, unconditionally, on *every* write — with a large vault
        # that alone is enough index churn per single-entity write to trip a DuckDB
        # "failed to delete all rows from index" corruption. A file whose content is
        # byte-identical to what's already indexed has nothing to gain from redoing
        # that (by far the largest) part of the churn — skip it. Statement
        # reification stays unconditional below: it's owner-scoped (a handful of
        # rows, not the whole vault) and pass 2's edge processing always re-derives
        # every statement's edges, so skipping reification here would just leave
        # pass 2 re-inserting duplicate edges against stale statement nodes.
        existing = store.get_node(uri)
        # Path must match too, not just content: a slug/filename rename leaves the
        # frontmatter+body (and so content_hash) untouched but must still update the
        # stored path, or a future read/resolve keeps pointing at the old location.
        unchanged = existing is not None and existing.content_hash == content_hash and existing.path == rel
        # Hot-path skip (incremental-reindex): on a per-write reindex an unchanged
        # entity already has a current node and current edges, so skip all of pass 1
        # (upsert, strength, statement reification) AND pass 2 (edge re-derivation) for
        # it. Inbound pending edges that now resolve to a changed entity are promoted
        # after pass 2. Full reindex leaves this off and re-derives everything.
        if unchanged and changed_only:
            continue
        if not unchanged:
            store.upsert_node(
                Node(
                    uri=uri,
                    type=type_,
                    id=id_,
                    title=str(title) if title else None,
                    path=rel,
                    content_hash=content_hash,
                    projection_status=projection_status,
                    legal_name=legal_name,
                    aliases=aliases,
                    props=_frontmatter_props(doc.frontmatter),
                    # What the file itself said, beside the resolved answers above. The
                    # path wins for both (ADR 0032, okf-type-rename); keeping the
                    # declared spelling is what lets `validate_vault` report the
                    # disagreement without re-parsing the file it just parsed.
                    declared_id=_declared(doc.frontmatter.get("id")),
                    declared_type=_declared(doc.frontmatter.get("type")),
                ),
            )
            nodes_upserted += 1
            # Canonicalize evidence strength (evidence-strength-and-basis D3): resolve the
            # effective tier (authored, else kind default) and store it as the queryable
            # ``strength`` property, so a kind default surfaces even though it was never
            # authored. Overrides the raw auto-projected value from upsert_node.
            strength = _effective_strength(doc.frontmatter, schema)
            if strength:
                store.set_prop(uri, "strength", strength)
        # Reify statements (reify-statements D7): only kinds that opt in
        # (supports_statements) own derived statement nodes. Sweep the prior
        # projection first (owner-scoped), so an edited/removed statement leaves no
        # orphan, then upsert one fileless node per well-formed entry.
        stmt_specs: list[StatementSpec] = []
        if schema is not None and schema.supports_statements:
            # Sweep-then-emit is only safe as one unit. On autocommit the DELETE landed
            # alone, so a failure before the upserts left the owner with no statement
            # nodes at all — and `changed_only` never revisits it, because the content
            # hash is unchanged. See the pass 2 comment below.
            with store.transaction():
                store.delete_derived_from(uri)
                stmt_specs = statement_specs(uri, doc.frontmatter)
                for spec in stmt_specs:
                    stmt_id = spec.uri.rsplit("/", 1)[-1]
                    store.upsert_node(Node(uri=spec.uri, type=STATEMENT_TYPE, id=stmt_id, title=spec.content, path=None, derived_from=uri))
        relation_names = schema.relation_names() if schema is not None else {}
        discovered.append((uri, captures, doc.frontmatter, doc.body, stmt_specs, relation_names))

    edges_upserted = 0
    for uri, _captures, fm, body, stmt_specs, relation_names in discovered:
        # One entity's edges are re-derived as one unit. Deleting and re-emitting on
        # autocommit meant a crash between them committed the DELETE by itself: the
        # entity was left with ZERO outgoing edges, and nothing ever noticed, because
        # the next `changed_only` pass reads an unchanged content hash and skips the
        # file forever. Per entity rather than per batch so a redo after a crash costs
        # one entity; the transaction is cheap at this granularity (measured: no
        # difference on a full vault reindex).
        with store.transaction():
            store.delete_edges_from(uri)
            edges_upserted += _index_edges_for(uri, fm, body, stmt_specs, relation_names, store)

    # --- bind, once, after the walk -----------------------------------------
    # Extraction above emitted every reference pending, keyed on the text as authored,
    # and read nothing about any other entity. Everything that needs the rest of the
    # graph happens here, in this order: containment (a path lookup), then link
    # resolution, then the statement basis — which is derived from the STRENGTH of
    # bound evidence and so cannot be known until the binding is done.
    #
    # This also replaces two full pending scans per write, each running `resolve` per
    # ROW: one here after pass 2, and a second sweep over `broken_refs` in the entity
    # router. `bind_all_pending` resolves per distinct TEXT and binds in one statement.
    # Measured, and it is NOT why this was worth doing: per-write cost is unchanged
    # (~2.6 s median at 2,500 notes, both before and after). Those scans ran over a few
    # hundred pending rows, which is nothing beside reading 2,500 files — the walk is
    # the cost, and `a2kay-bwn` is the issue about the walk.
    edges_upserted += _bind_containment(store, schemas)
    store.bind_all_pending()
    derive_statement_basis(store)

    return IndexStats(nodes_upserted=nodes_upserted, edges_upserted=edges_upserted, pending_edges=len(store.pending_edges()))


def _bind_containment(store: GraphStore, schemas: dict[str, EntityType]) -> int:
    """Bind ``contained_in`` for every node that still lacks it.

    Asked of the whole graph rather than of the entities just walked, and that is the
    fix rather than a convenience: a child is indexed once and then skipped by the
    content-hash check, so the moment its parent appears is precisely a moment the
    child is not being walked. Driving this off the walk left the child unbound
    forever, and a full rebuild disagreed with an incremental one.

    Normally the candidate list is empty, or holds only the nodes that genuinely have
    no container (a top-level project, a loose note) — those cost one reverse-match
    each and bind nothing.
    """
    container_types = [name for name, schema in schemas.items() if schema.effective_shape() == "container"]
    nestable_types = [name for name, schema in schemas.items() if "{parent_path}" in schema.file_pattern]
    if not container_types or not nestable_types:
        return 0
    pairs: list[tuple[str, str]] = []
    for uri, type_, rel in store.nodes_missing_containment(nestable_types):
        schema = schemas.get(type_)
        if schema is None:
            continue
        captures = fp.reverse_match(schema.file_pattern, rel)
        parent_path = (captures or {}).get("parent_path")
        if parent_path:
            pairs.append((uri, parent_path))
    return store.bind_containment(pairs, container_types)


def _index_edges_for(
    uri: str,
    fm: dict[str, Any],
    body: str,
    stmt_specs: list[StatementSpec],
    relation_names: dict[str, RelationSpec],
    store: GraphStore,
) -> int:
    """Emit one entity's edges. Returns how many were emitted.

    A pure function of THIS entity's file: it reads nothing about any other entity,
    and every reference goes out pending, keyed on the text as authored.
    ``index_vault`` binds them once after the walk. That is what makes an incremental
    pass equal a full rebuild — resolving here made a unit's output depend on which
    units had already been walked.

    The edge rule (generic-edge-extraction D-A): a frontmatter value becomes an edge
    only when it is authored as an explicit ``[[wikilink]]`` (any field, declared or
    not — ``edge_type`` is the relation name when the field is declared, else
    ``references``), or the field name matches one of ``relation_names`` (the kind's
    declared relations) and the value is a bare ref string (``edge_type`` = that
    relation's name). Everything else — a bare value in an undeclared, non-wikilink
    field — is never an edge candidate; it is still projected as a ``node_prop`` by
    ``_frontmatter_props`` (unaffected by this rule, D-A task 2.4).
    """
    edges = 0

    # Statement reification edges (reify-statements D2). ``statements`` is skipped by
    # the generic frontmatter-ref loop below (it is not a ref field); its edges run
    # off the reified statement node instead.
    for spec in stmt_specs:
        e, p = index_statement_edges(uri, spec, store)
        edges += e + p

    for field_name, value in fm.items():
        if value is None:
            continue
        relation = relation_names.get(field_name)
        for ref_text in _coerce_ref_strings(value):
            anchor = wikilink_anchor(ref_text)
            if anchor is not None:
                edge_type = relation.name if relation is not None else "references"
                emit_relation_edge(store, uri, edge_type, anchor, authored="wikilink")
            elif relation is not None:
                emit_relation_edge(store, uri, relation.name, ref_text, authored="ref")
            else:
                continue  # bare, undeclared: a node_prop only, never an edge
            edges += 1

    for link in Markdown(body).wikilinks:
        store.upsert_edge(
            Edge(
                source_uri=uri,
                target_uri=None,
                edge_type="mention",
                origin="pending",
                source_span=str(link.span[0]),
                target_name_text=link.anchor,
                authored="wikilink",
            ),
        )
        edges += 1

    return edges


# Frontmatter fields NOT projected into node_prop (generic-node-properties D3): the
# structural fields already held as node columns, and the nested ``statements`` block
# (reified separately, not a scalar). Every other scalar/list-of-scalar field becomes a
# generic queryable property.
_PROP_SKIP_FIELDS = NODE_FIELD_COLUMNS | {"statements"}

_PROP_SCALARS = (str, int, float, bool)


def _frontmatter_props(fm: dict[str, Any]) -> tuple[tuple[str, str], ...]:
    """Project a node's scalar/list-of-scalar frontmatter into ``(key, value)`` prop pairs.

    Skips structural fields and ``statements`` (D3), ``None``/empty values, and nested
    objects. A list field is expanded to one pair per scalar element, so a membership
    filter (``where={tags: "x"}``) matches. Values are stringified (the prop store is
    text, matching the query wire).
    """
    props: list[tuple[str, str]] = []
    for key, value in fm.items():
        if key in _PROP_SKIP_FIELDS or value is None:
            continue
        if isinstance(value, _PROP_SCALARS):
            text = str(value).strip()
            if text:
                props.append((key, text))
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, _PROP_SCALARS) and not is_empty(item):
                    text = str(item).strip()
                    if text:
                        props.append((key, text))
    return tuple(props)


def _effective_strength(fm: dict[str, Any], schema: EntityType | None) -> str | None:
    """A node's effective evidence strength (evidence-strength-and-basis D3).

    Authored ``strength`` wins when it is a known tier; else the kind's
    ``default_strength`` if declared; else none. Canonicalizes a kind default into a
    value the indexer can store as a queryable ``strength`` property.
    """
    authored = fm.get("strength")
    if isinstance(authored, str) and authored.strip() in KNOWN_STRENGTHS:
        return authored.strip()
    if schema is not None and schema.default_strength in KNOWN_STRENGTHS:
        return schema.default_strength
    return None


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


__all__ = ["IndexStats", "id_mismatches", "index_vault", "type_mismatches"]
