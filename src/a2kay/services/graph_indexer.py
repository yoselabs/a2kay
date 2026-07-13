"""GraphIndexer — vault scanner that populates the GraphStore.

Walks the vault, parses each `.md` file's frontmatter + body, and emits:

- one node row per entity (resolved via ``file_pattern`` → type, id, title)
- one edge row per outgoing reference:
  - ``edge_type='contained_in'`` from child → parent, derived from the file's
    own path (the ``parent_path`` capture of its ``file_pattern`` match) —
    never from a frontmatter field.
  - ``edge_type='wikilink'`` for each ``[[…]]`` in the body, resolved
    against existing nodes; unresolved becomes ``origin='pending'`` with
    ``target_name_text`` set.
  - ``edge_type='frontmatter_ref'`` for typed relations declared in the
    type schema (e.g., Project's ``timeline``).

Two-pass scan keeps things simple: pass 1 creates all nodes, pass 2 resolves
edges against the now-populated node table. Idempotent: re-running over an
unchanged vault produces no net change.

The indexer is intentionally a function family (not a class) — it has no
state beyond the schemas dict and the GraphStore it writes to.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2kay.core import file_pattern as fp
from a2kay.core import frontmatter_io, version
from a2kay.core.basis import KNOWN_STRENGTHS, basis_from_strengths
from a2kay.core.links import WIKILINK_RE, canonical_id, link_anchor
from a2kay.core.uri import STATEMENT_TYPE, EntityURI, statement_uri
from a2kay.services.graph_store import Edge, GraphStore, Node

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from a2kay.core.schema import EntityType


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


def _iter_md_files(vault: Path) -> Iterable[Path]:
    for path in vault.rglob("*.md"):
        if not path.is_file():
            continue
        rel = path.relative_to(vault)
        # Dot-dirs are config/scaffolding, never vault content: skip `.a2kay/`
        # (portable config, templates, prompt), `.git/`, etc.
        if any(part.startswith(".") for part in rel.parts[:-1]):
            continue
        # Distilled overlays (ADR 0016) are agent-regenerated views, never
        # entities: skip any `*.distilled.md` so they make no nodes or edges.
        if path.name.endswith(".distilled.md"):
            continue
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
        if source not in (None, ""):
            return canonical_id(source)
    return canonical_id(path.stem)


def id_mismatches(
    nodes: Iterable[Node],
    schema_for: Callable[[str], EntityType | None],
    vault_root: Path,
) -> list[tuple[Node, str, str]]:
    """Nodes whose raw frontmatter ``id`` disagrees with their folder/path id.

    Returns ``(node, frontmatter_id, path_id)`` triples. Identity is now the
    **folder/path** id (ADR 0032), so ``node.id`` already equals the path id — the
    check therefore re-reads each node's frontmatter to recover the raw ``id`` field
    and compares it against the path-captured id. ``schema_for`` maps a type name to
    its schema (``None`` → skip). ``vault_root`` roots the frontmatter re-read.

    Comparison is on the canonical id form, so a padding-only difference
    (``85`` vs ``085``) is **not** a mismatch — only a genuine number drift
    (``42`` in folder ``052``) or a non-standard format (``P095`` vs ``095``) is.
    The folder wins; the frontmatter id is flagged for cleanup.
    """
    out: list[tuple[Node, str, str]] = []
    for node in nodes:
        schema = schema_for(node.type)
        if schema is None or not node.path:
            continue
        captures = fp.reverse_match(schema.file_pattern, node.path)
        if captures is None:
            continue
        path_id = captures.get("id")
        if not path_id:
            continue
        try:
            fm = frontmatter_io.read(vault_root / node.path).frontmatter
        except (OSError, ValueError):
            continue
        raw_fm_id = fm.get("id")
        if raw_fm_id in (None, ""):
            continue
        if canonical_id(raw_fm_id) != canonical_id(path_id):
            out.append((node, str(raw_fm_id), str(path_id)))
    return out


def type_mismatches(
    nodes: Iterable[Node],
    schemas: dict[str, EntityType],
    vault_root: Path,
) -> list[tuple[Node, str, str]]:
    """Nodes whose declared frontmatter ``type`` disagrees with their path-inferred type.

    Returns ``(node, frontmatter_type, path_type)`` triples (okf-type-rename). The
    path stays authoritative: the declared ``type:`` is an OKF-readable mirror, so a
    disagreement is a ``type_mismatch`` finding flagged for cleanup (the path wins).
    Each node's frontmatter is re-read to recover the raw ``type`` field; the
    path-inferred type is computed purely from the path (the stored ``type`` hint is
    dropped so a stale declaration cannot bias identification onto its own value).

    Absent ``type:`` is **not** a mismatch (the path is authoritative; a hand-authored
    file simply has not declared its type). Mirrors :func:`id_mismatches`.
    """
    out: list[tuple[Node, str, str]] = []
    for node in nodes:
        if not node.path:
            continue
        try:
            fm = frontmatter_io.read(vault_root / node.path).frontmatter
        except (OSError, ValueError):
            continue
        declared = fm.get("type")
        if declared in (None, ""):
            continue
        fm_without_hint = {k: v for k, v in fm.items() if k != "type"}
        identified = fp.identify_type(node.path, fm_without_hint, schemas)
        if identified is None:
            continue
        path_type = identified[0]
        if str(declared) != path_type:
            out.append((node, str(declared), path_type))
    return out


def index_vault(
    vault: Path,
    schemas: dict[str, EntityType],
    store: GraphStore,
    *,
    changed_only: bool = False,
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

    discovered: list[tuple[str, dict[str, str], dict[str, Any], str, list[_StatementSpec]]] = []
    for path in _iter_md_files(vault):
        rel = str(path.relative_to(vault))
        try:
            doc = frontmatter_io.read(path)
        except (frontmatter_io.FrontmatterError, Exception):
            # Real vaults contain non-conforming YAML (Obsidian field templates,
            # legacy headers, partial edits). Skipping is the spec'd posture:
            # un-frontmattered files are warned-not-blocked per validate_vault.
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
        raw_status = doc.frontmatter.get("projection_status")
        projection_status = str(raw_status) if raw_status not in (None, "") else None
        # Identity resolution keys (kernel-identity): legal_name + aliases from
        # frontmatter, read by presence so they work on any kind that carries them.
        raw_legal = doc.frontmatter.get("legal_name")
        legal_name = str(raw_legal) if raw_legal not in (None, "") else None
        raw_aliases = doc.frontmatter.get("aliases")
        aliases = tuple(str(a) for a in raw_aliases if a not in (None, "")) if isinstance(raw_aliases, list) else ()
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
        stmt_specs: list[_StatementSpec] = []
        if schema is not None and schema.supports_statements:
            store.delete_derived_from(uri)
            stmt_specs = _statement_specs(uri, doc.frontmatter)
            for spec in stmt_specs:
                stmt_id = spec.uri.rsplit("/", 1)[-1]
                store.upsert_node(Node(uri=spec.uri, type=STATEMENT_TYPE, id=stmt_id, title=spec.content, path=None, derived_from=uri))
        discovered.append((uri, captures, doc.frontmatter, doc.body, stmt_specs))

    edges_upserted = 0
    pending_edges = 0
    for uri, captures, fm, body, stmt_specs in discovered:
        store.delete_edges_from(uri)
        e, p = _index_edges_for(uri, captures, fm, body, stmt_specs, store)
        edges_upserted += e
        pending_edges += p

    if changed_only and discovered:
        _promote_inbound_pending(store, {uri for uri, *_ in discovered})

    return IndexStats(nodes_upserted=nodes_upserted, edges_upserted=edges_upserted, pending_edges=pending_edges)


def _promote_inbound_pending(store: GraphStore, changed_uris: set[str]) -> None:
    """Bind pending edges that now resolve to a just-changed entity (incremental-reindex).

    In ``changed_only`` mode the other entities' edges were not re-derived, so a
    pre-existing pending edge naming a just-changed entity would stay unresolved. Re-check
    every pending edge against the changed set and promote those that now resolve —
    mirroring what a full pass 2 does for the inbound direction.
    """
    for edge in store.broken_refs():
        name = edge.target_name_text
        if not name:
            continue
        target_uri, _candidates = store.resolve(name, source_type="unknown")
        if target_uri in changed_uris:
            store.promote_pending(edge.source_uri, name, target_uri)


def _index_edges_for(
    uri: str,
    captures: dict[str, str],
    fm: dict[str, Any],
    body: str,
    stmt_specs: list[_StatementSpec],
    store: GraphStore,
) -> tuple[int, int]:
    """Emit edges for a single entity. Returns ``(edges_upserted, pending_edges)``."""
    edges = 0
    pending = 0

    # Statement reification edges (reify-statements D2). ``statements`` is skipped by
    # the generic frontmatter-ref loop below (it is not a ref field); its edges run
    # off the reified statement node instead.
    for spec in stmt_specs:
        e, p = _index_statement_edges(uri, spec, store)
        edges += e
        pending += p

    parent_path = captures.get("parent_path")
    if parent_path:
        parent_uri = _find_uri_for_path(store, parent_path)
        if parent_uri:
            store.upsert_edge(Edge(source_uri=uri, target_uri=parent_uri, edge_type="contained_in", origin="contained_in"))
            edges += 1

    for field_name, value in fm.items():
        if field_name in {"id", "type", "title", "tags", "statements"} or value is None:
            continue
        for ref_text in _coerce_ref_strings(value):
            target_uri, candidates = store.resolve(ref_text, source_type="unknown")
            if target_uri:
                store.upsert_edge(Edge(source_uri=uri, target_uri=target_uri, edge_type="frontmatter_ref", origin="frontmatter_ref"))
                edges += 1
            elif candidates:
                store.upsert_edge(
                    Edge(source_uri=uri, target_uri=None, edge_type="frontmatter_ref", origin="pending", target_name_text=ref_text),
                )
                pending += 1

    for match in WIKILINK_RE.finditer(body):
        link_text = match.group(1).strip()
        target_uri, _candidates = store.resolve(link_text, source_type="unknown")
        if target_uri:
            store.upsert_edge(
                Edge(source_uri=uri, target_uri=target_uri, edge_type="wikilink", origin="wikilink", source_span=str(match.start())),
            )
            edges += 1
        else:
            store.upsert_edge(
                Edge(
                    source_uri=uri,
                    target_uri=None,
                    edge_type="wikilink",
                    origin="pending",
                    source_span=str(match.start()),
                    target_name_text=link_text,
                ),
            )
            pending += 1

    return edges, pending


# Frontmatter fields NOT projected into node_prop (generic-node-properties D3): the
# structural fields already held as node columns, and the nested ``statements`` block
# (reified separately, not a scalar). Every other scalar/list-of-scalar field becomes a
# generic queryable property.
_PROP_SKIP_FIELDS = frozenset({"id", "type", "title", "path", "projection_status", "statements"})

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
                if isinstance(item, _PROP_SCALARS) and item not in (None, ""):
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


def _strength_of(store: GraphStore, uri: str) -> str | None:
    """The ``strength`` property currently indexed for ``uri`` (or ``None``)."""
    return dict(store.props_for(uri)).get("strength")


@dataclass(frozen=True)
class _StatementSpec:
    """A well-formed statement ready to reify (reify-statements). ``uri`` is the
    deterministic statement-node identity; ``link``/``evidence`` are the raw authored
    link strings (unwrapped at edge time via ``link_anchor``)."""

    uri: str
    content: str
    link: str | None
    evidence: tuple[str, ...]
    attributed_to: str | None


def _statement_specs(subject_uri: str, fm: dict[str, Any]) -> list[_StatementSpec]:
    """Parse a subject's ``statements`` frontmatter into reifiable specs.

    Defensive by design (tasks 2.4): a non-list ``statements``, a non-dict entry, or an
    entry without a non-empty string ``content`` is skipped — validation already warns on
    these; the indexer must never crash the whole scan on one malformed statement. Two
    entries with identical ``content`` collapse to one spec (same deterministic URI).
    """
    raw = fm.get("statements")
    if not isinstance(raw, list):
        return []
    specs: dict[str, _StatementSpec] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        content = entry.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        link = entry.get("link")
        link_str = link if isinstance(link, str) and link.strip() else None
        raw_ev = entry.get("evidence")
        evidence = tuple(e for e in raw_ev if isinstance(e, str) and e.strip()) if isinstance(raw_ev, list) else ()
        attributed_to = entry.get("attributed_to")
        attributed_to_str = attributed_to if isinstance(attributed_to, str) and attributed_to.strip() else None
        spec = _StatementSpec(
            uri=statement_uri(subject_uri, content),
            content=content,
            link=link_str,
            evidence=evidence,
            attributed_to=attributed_to_str,
        )
        specs[spec.uri] = spec  # identical content collapses to one node
    return list(specs.values())


def _index_statement_edges(subject_uri: str, spec: _StatementSpec, store: GraphStore) -> tuple[int, int]:
    """Emit a statement's edges (reify-statements D2): ``has_statement`` (subject→stmt,
    structural) plus ``about``/``supported_by`` (stmt→target), the latter through the
    shared resolve/pending path so a not-yet-existing target auto-binds on a later index.
    Also derives the statement's ``basis`` (evidence-strength-and-basis D4) from the
    strengths of its resolved ``supported_by`` targets. Returns
    ``(edges_upserted, pending_edges)``."""
    edges = 1
    pending = 0
    store.upsert_edge(Edge(source_uri=subject_uri, target_uri=spec.uri, edge_type="has_statement", origin="derived"))
    refs = [
        (spec.link, "about"),
        (spec.attributed_to, "attributed_to"),
        *[(ev, "supported_by") for ev in spec.evidence],
    ]
    resolved_evidence: list[str] = []
    for link_text, edge_type in refs:
        if not link_text:
            continue
        anchor = link_anchor(link_text)
        target_uri, _candidates = store.resolve(anchor, source_type="unknown")
        if target_uri:
            store.upsert_edge(Edge(source_uri=spec.uri, target_uri=target_uri, edge_type=edge_type, origin="frontmatter_ref"))
            edges += 1
            if edge_type == "supported_by":
                resolved_evidence.append(target_uri)
        else:
            store.upsert_edge(Edge(source_uri=spec.uri, target_uri=None, edge_type=edge_type, origin="pending", target_name_text=anchor))
            pending += 1
    # Basis = strongest strength over resolved evidence, floor asserted (D4). Pending
    # evidence contributes nothing; a later reindex that resolves it upgrades the basis.
    store.set_prop(spec.uri, "basis", basis_from_strengths(_strength_of(store, t) for t in resolved_evidence))
    return edges, pending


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
        for item in value:
            out.extend(_coerce_ref_strings(item))
    return out


def _find_uri_for_path(store: GraphStore, rel_path_prefix: str) -> str | None:
    """Best-effort: find a node whose ``path`` is under ``rel_path_prefix``.

    For ``parent_path="Projects/136-a2kay"`` we want the node at
    ``Projects/136-a2kay/README.md``.
    """
    return store.find_node_under_path(rel_path_prefix)


__all__ = ["IndexStats", "id_mismatches", "index_vault", "type_mismatches"]
