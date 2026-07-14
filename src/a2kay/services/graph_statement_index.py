"""Statement parsing + edge emission (reify-statements D2, generic-edge-extraction D-B).

Split out of ``graph_indexer.py`` (AK014 500-SLOC): a subject's ``statements``
frontmatter block is a self-contained sub-concern — parse it into reifiable specs,
then emit each spec's structural + wikilink-gated edges — that the two-pass indexer
delegates to per entity. Statement *reification* (node identity, ``has_statement``,
``basis`` from resolved ``supported_by``) is unchanged from before this split; only
which sub-values become resolvable edges follows the shared wikilink gate in
``graph_edge_rules``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from a2kay.core.basis import basis_from_strengths
from a2kay.core.uri import statement_uri
from a2kay.services.graph_edge_rules import emit_relation_edge, wikilink_anchor
from a2kay.services.graph_store import Edge

if TYPE_CHECKING:
    from a2kay.services.graph_store import GraphStore

# The statement reification contract (generic-edge-extraction D-B): each sub-field's
# fixed edge_type, declared once here rather than branched per field. `link`/
# `evidence`/`attributed_to` only become edges when authored as an explicit
# `[[wikilink]]` — the same gate D-A applies to top-level frontmatter fields; a bare
# (non-wikilink) sub-value stays a statement property, never an edge.
STATEMENT_RELATIONS: dict[str, str] = {
    "link": "about",
    "attributed_to": "attributed_to",
    "evidence": "supported_by",
}


@dataclass(frozen=True)
class StatementSpec:
    """A well-formed statement ready to reify (reify-statements). ``uri`` is the
    deterministic statement-node identity; ``link``/``evidence``/``attributed_to`` are
    the raw authored strings (wikilink-gated + unwrapped at edge time)."""

    uri: str
    content: str
    link: str | None
    evidence: tuple[str, ...]
    attributed_to: str | None


def statement_specs(subject_uri: str, fm: dict[str, Any]) -> list[StatementSpec]:
    """Parse a subject's ``statements`` frontmatter into reifiable specs.

    Defensive by design: a non-list ``statements``, a non-dict entry, or an entry
    without a non-empty string ``content`` is skipped — validation already warns on
    these; the indexer must never crash the whole scan on one malformed statement. Two
    entries with identical ``content`` collapse to one spec (same deterministic URI).
    """
    raw = fm.get("statements")
    if not isinstance(raw, list):
        return []
    specs: dict[str, StatementSpec] = {}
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
        spec = StatementSpec(
            uri=statement_uri(subject_uri, content),
            content=content,
            link=link_str,
            evidence=evidence,
            attributed_to=attributed_to_str,
        )
        specs[spec.uri] = spec  # identical content collapses to one node
    return list(specs.values())


def _strength_of(store: GraphStore, uri: str) -> str | None:
    """The ``strength`` property currently indexed for ``uri`` (or ``None``)."""
    return dict(store.props_for(uri)).get("strength")


def index_statement_edges(subject_uri: str, spec: StatementSpec, store: GraphStore) -> tuple[int, int]:
    """Emit a statement's edges (reify-statements D2, generic-edge-extraction D-B):
    ``has_statement`` (subject→stmt, structural, always) plus ``about``/``supported_by``/
    ``attributed_to`` (stmt→target) for each sub-value authored as an explicit
    ``[[wikilink]]`` — a bare sub-value is a statement property, never an edge. Wikilink
    edges resolve through the shared resolve/pending path so a not-yet-existing target
    auto-binds on a later index. Also derives the statement's ``basis``
    (evidence-strength-and-basis D4) from the strengths of its resolved ``supported_by``
    targets. Returns ``(edges_upserted, pending_edges)``."""
    edges = 1
    pending = 0
    store.upsert_edge(Edge(source_uri=subject_uri, target_uri=spec.uri, edge_type="has_statement", origin="derived"))
    sub_values: list[tuple[str, str]] = [
        *([(spec.link, STATEMENT_RELATIONS["link"])] if spec.link else []),
        *([(spec.attributed_to, STATEMENT_RELATIONS["attributed_to"])] if spec.attributed_to else []),
        *[(ev, STATEMENT_RELATIONS["evidence"]) for ev in spec.evidence],
    ]
    resolved_evidence: list[str] = []
    for raw_value, edge_type in sub_values:
        anchor = wikilink_anchor(raw_value)
        if anchor is None:
            continue  # bare provenance: a statement property, never an edge
        e, p, target_uri = emit_relation_edge(store, spec.uri, edge_type, anchor, authored="wikilink")
        edges += e
        pending += p
        if edge_type == "supported_by" and target_uri:
            resolved_evidence.append(target_uri)
    # Basis = strongest strength over resolved evidence, floor asserted (D4). Pending
    # evidence contributes nothing; a later reindex that resolves it upgrades the basis.
    store.set_prop(spec.uri, "basis", basis_from_strengths(_strength_of(store, t) for t in resolved_evidence))
    return edges, pending


__all__ = ["STATEMENT_RELATIONS", "StatementSpec", "index_statement_edges", "statement_specs"]
