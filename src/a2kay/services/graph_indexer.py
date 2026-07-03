"""GraphIndexer — vault scanner that populates the GraphStore.

Walks the vault, parses each `.md` file's frontmatter + body, and emits:

- one node row per entity (resolved via ``file_pattern`` → kind, id, title)
- one edge row per outgoing reference:
  - ``edge_kind='contained_in'`` from child → parent when frontmatter has
    a ``parent`` field (or per kind's ``required_relations``).
  - ``edge_kind='wikilink'`` for each ``[[…]]`` in the body, resolved
    against existing nodes; unresolved becomes ``origin='pending'`` with
    ``target_name_text`` set.
  - ``edge_kind='frontmatter_ref'`` for typed relations declared in the
    kind schema (e.g., Project's ``timeline``).

Two-pass scan keeps things simple: pass 1 creates all nodes, pass 2 resolves
edges against the now-populated node table. Idempotent: re-running over an
unchanged vault produces no net change.

The indexer is intentionally a function family (not a class) — it has no
state beyond the schemas dict and the GraphStore it writes to.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2kay.core import file_pattern as fp
from a2kay.core import frontmatter_io, version
from a2kay.core.uri import EntityURI
from a2kay.services.graph_store import Edge, GraphStore, Node

if TYPE_CHECKING:
    from collections.abc import Iterable

    from a2kay.core.schema import KindSchema

_WIKILINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]*))?\]\]")


@dataclass(frozen=True)
class IndexStats:
    nodes_upserted: int
    edges_upserted: int
    pending_edges: int


def _pattern_specificity(pattern: str) -> int:
    """Literal-character count of a file_pattern (placeholders stripped).

    A pattern with more fixed structure constrains a path more tightly, so a
    path that satisfies it is a stronger kind signal. Used to break multi-match
    ties deterministically.
    """
    return len(fp.PLACEHOLDER_RE.sub("", pattern))


def _identify_kind(
    rel_path: str,
    frontmatter: dict[str, Any],
    schemas: dict[str, KindSchema],
) -> tuple[str, dict[str, str]] | None:
    """Return ``(kind_name, captures)`` for a path, or ``None``.

    Trust frontmatter ``kind`` first when its file_pattern matches (lets users
    move files between kinds by editing frontmatter without renaming). When
    frontmatter does not decide, pick deterministically among ALL matching
    patterns: most specific (greatest literal-char count) wins, ties broken by
    kind name. This never depends on schema registration (dict) order.
    """
    declared = frontmatter.get("kind")
    if isinstance(declared, str) and declared in schemas:
        match = fp.reverse_match(schemas[declared].file_pattern, rel_path)
        if match is not None:
            return declared, match

    candidates: list[tuple[int, str, dict[str, str]]] = []
    for name, schema in schemas.items():
        match = fp.reverse_match(schema.file_pattern, rel_path)
        if match is not None:
            candidates.append((_pattern_specificity(schema.file_pattern), name, match))
    if not candidates:
        return None
    # Most specific first (-specificity ascending), then lexicographic kind name.
    _, name, match = min(candidates, key=lambda c: (-c[0], c[1]))
    return name, match


def _entity_uri(kind: str, id_: str) -> str:
    return str(EntityURI(kind=kind, id=id_))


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

    Preference order:
    1. ``id`` capture from the file_pattern
    2. ``id`` frontmatter field
    3. ``slug`` capture
    4. file stem
    """
    for source in (captures.get("id"), fm.get("id"), captures.get("slug")):
        if source not in (None, ""):
            return str(source)
    return path.stem


def index_vault(
    vault: Path,
    schemas: dict[str, KindSchema],
    store: GraphStore,
) -> IndexStats:
    """Two-pass index of ``vault`` into ``store``.

    Idempotent: running twice over an unchanged vault produces identical state.
    Stale edges are dropped per-entity before re-adding.
    """
    nodes_upserted = 0

    discovered: list[tuple[str, dict[str, str], dict[str, Any], str]] = []
    for path in _iter_md_files(vault):
        rel = str(path.relative_to(vault))
        try:
            doc = frontmatter_io.read(path)
        except (frontmatter_io.FrontmatterError, Exception):
            # Real vaults contain non-conforming YAML (Obsidian field templates,
            # legacy headers, partial edits). Skipping is the spec'd posture:
            # un-frontmattered files are warned-not-blocked per validate_vault.
            continue
        ident = _identify_kind(rel, doc.frontmatter, schemas)
        if ident is None:
            continue
        kind, captures = ident
        entity_id = _id_for(captures, doc.frontmatter, path)
        uri = _entity_uri(kind, entity_id)
        title = doc.frontmatter.get("title")
        store.upsert_node(
            Node(
                uri=uri,
                kind=kind,
                id=entity_id,
                title=str(title) if title else None,
                path=rel,
                content_hash=version.compute_version(doc),
            ),
        )
        nodes_upserted += 1
        discovered.append((uri, captures, doc.frontmatter, doc.body))

    edges_upserted = 0
    pending_edges = 0
    for uri, captures, fm, body in discovered:
        store.delete_edges_from(uri)
        e, p = _index_edges_for(uri, captures, fm, body, store)
        edges_upserted += e
        pending_edges += p

    return IndexStats(nodes_upserted=nodes_upserted, edges_upserted=edges_upserted, pending_edges=pending_edges)


def _index_edges_for(
    uri: str,
    captures: dict[str, str],
    fm: dict[str, Any],
    body: str,
    store: GraphStore,
) -> tuple[int, int]:
    """Emit edges for a single entity. Returns ``(edges_upserted, pending_edges)``."""
    edges = 0
    pending = 0

    parent_path = captures.get("parent_path")
    if parent_path:
        parent_uri = _find_uri_for_path(store, parent_path)
        if parent_uri:
            store.upsert_edge(Edge(source_uri=uri, target_uri=parent_uri, edge_kind="contained_in", origin="contained_in"))
            edges += 1

    for field_name, value in fm.items():
        if field_name in {"id", "kind", "title", "tags"} or value is None:
            continue
        for ref_text in _coerce_ref_strings(value):
            target_uri, candidates = store.resolve(ref_text, source_kind="unknown")
            if target_uri:
                store.upsert_edge(Edge(source_uri=uri, target_uri=target_uri, edge_kind="frontmatter_ref", origin="frontmatter_ref"))
                edges += 1
            elif candidates:
                store.upsert_edge(
                    Edge(source_uri=uri, target_uri=None, edge_kind="frontmatter_ref", origin="pending", target_name_text=ref_text),
                )
                pending += 1

    for match in _WIKILINK_RE.finditer(body):
        link_text = match.group(1).strip()
        target_uri, _candidates = store.resolve(link_text, source_kind="unknown")
        if target_uri:
            store.upsert_edge(
                Edge(source_uri=uri, target_uri=target_uri, edge_kind="wikilink", origin="wikilink", source_span=str(match.start())),
            )
            edges += 1
        else:
            store.upsert_edge(
                Edge(
                    source_uri=uri,
                    target_uri=None,
                    edge_kind="wikilink",
                    origin="pending",
                    source_span=str(match.start()),
                    target_name_text=link_text,
                ),
            )
            pending += 1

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


__all__ = ["IndexStats", "index_vault"]
