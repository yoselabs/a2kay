"""GraphRouter — read-only queries over the derived graph index.

All verbs read the DuckDB sidecar; none mutate the vault. Broken-ref diagnosis
is enriched with RapidFuzz suggestions (the only place fuzzy matching lives —
the resolver layer stays exact-id per ADR 0006). ``proposed_edges`` reserves
the v0.2+ NER namespace and returns ``[]`` today.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import a2kit
from rapidfuzz import fuzz, process

from a2kay.core.audit_middleware import audited
from a2kay.routers.responses import BrokenRefRow, SchemaFindingRow, ValidateVaultReport, WalkEdge, WalkResult
from a2kay.services.graph_indexer import id_mismatches

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.services.graph_store import GraphStore
    from a2kay.services.validation import ValidationService

_SUGGEST_LIMIT = 3
_SUGGEST_CUTOFF = 60.0  # 0..100 RapidFuzz score


class GraphRouter(a2kit.Router):
    slug = "graph"

    def __init__(self, *, graph: GraphStore, validation: ValidationService, vault: Path) -> None:
        super().__init__()
        self._graph = graph
        self._validation = validation
        self._vault = vault
        self.audit = None

    @a2kit.list_("source_uri", "edge_kind", "origin")
    @audited("graph.backlinks")
    async def backlinks(self, *, kind: str, id: str, origin: str | None = None) -> list[dict[str, Any]]:
        uri = f"kay://entity/{kind}/{id}"
        edges = self._graph.backlinks(uri)
        if origin is not None:
            edges = [e for e in edges if e.origin == origin]
        return [{"source_uri": e.source_uri, "edge_kind": e.edge_kind, "origin": e.origin} for e in edges]

    @a2kit.list_("source_uri", "link_text", "reason", "suggested_targets")
    @audited("graph.broken_refs")
    async def broken_refs(self) -> list[dict[str, Any]]:
        nodes = self._graph.all_nodes()
        choices = {n.uri: (n.title or n.id) for n in nodes}
        out: list[dict[str, Any]] = []
        for edge in self._graph.broken_refs():
            link_text = edge.target_name_text or ""
            suggestions = _fuzzy_suggest(link_text, choices)
            out.append(
                {
                    "source_uri": edge.source_uri,
                    "link_text": link_text,
                    "reason": "not_found",
                    "suggested_targets": suggestions,
                },
            )
        return out

    @a2kit.list_("source_uri", "kind", "id", "title", "path")
    @audited("graph.contains")
    async def contains(self, *, kind: str, id: str) -> list[dict[str, Any]]:
        uri = f"kay://entity/{kind}/{id}"
        return [{"source_uri": n.uri, "kind": n.kind, "id": n.id, "title": n.title, "path": n.path} for n in self._graph.contains(uri)]

    @a2kit.list_("target_uri", "edge_kind", "origin")
    @audited("graph.contained_in")
    async def contained_in(self, *, kind: str, id: str) -> list[dict[str, Any]]:
        uri = f"kay://entity/{kind}/{id}"
        return [
            {"target_uri": e.target_uri, "edge_kind": e.edge_kind, "origin": e.origin}
            for e in self._graph.outgoing(uri)
            if e.edge_kind == "contained_in"
        ]

    @a2kit.read()
    @audited("graph.walk")
    async def walk(self, *, kind: str, id: str, steps: int = 1, edge_filter: list[str] | None = None) -> WalkResult:
        start = f"kay://entity/{kind}/{id}"
        visited: set[str] = {start}
        edges_seen: list[WalkEdge] = []
        frontier = [start]
        for _ in range(max(1, steps)):
            next_frontier: list[str] = []
            for node_uri in frontier:
                for e in [*self._graph.outgoing(node_uri), *self._graph.backlinks(node_uri)]:
                    if edge_filter and e.edge_kind not in edge_filter:
                        continue
                    neighbor = e.target_uri if e.source_uri == node_uri else e.source_uri
                    if neighbor is None:
                        continue
                    edges_seen.append(WalkEdge(source_uri=e.source_uri, target_uri=e.target_uri, edge_kind=e.edge_kind))
                    if neighbor not in visited:
                        visited.add(neighbor)
                        next_frontier.append(neighbor)
            frontier = next_frontier
        return WalkResult(nodes=sorted(visited), edges=edges_seen)

    @a2kit.read()
    @audited("graph.validate_vault")
    async def validate_vault(self) -> ValidateVaultReport:
        broken = self._graph.broken_refs()
        rows = [BrokenRefRow(source_uri=e.source_uri, link_text=e.target_name_text, reason="not_found") for e in broken]
        findings = self._validation.schema_consistency_findings()
        finding_rows = [SchemaFindingRow(kind=f.kind, check=f.check, reason=f.reason, severity="warn") for f in findings]
        # Folder↔frontmatter id mismatches (ADR 0032): the folder/path id is
        # authoritative, so a disagreeing frontmatter id is flagged for cleanup.
        # Severity honors per-kind overrides.
        for node, fm_id, path_id in id_mismatches(self._graph.all_nodes(), self._validation.schema_for, self._vault):
            finding_rows.append(
                SchemaFindingRow(
                    kind=node.kind,
                    check="id_mismatch",
                    reason=f"{node.uri}: frontmatter_id={fm_id} folder_id={path_id} (folder wins)",
                    severity=self._validation.severity_for("id_mismatch", node.kind),
                ),
            )
        summary = {"broken_ref": len(broken)}
        for row in finding_rows:
            summary[row.check] = summary.get(row.check, 0) + 1
        return ValidateVaultReport(broken_refs=rows, schema_findings=finding_rows, summary=summary)

    @a2kit.list_("source_uri", "target_uri", "edge_kind")
    @audited("graph.proposed_edges")
    async def proposed_edges(self) -> list[dict[str, Any]]:
        return []  # reserved for v0.2+ NER

    tools = (backlinks, broken_refs, contains, contained_in, walk, validate_vault, proposed_edges)


def _fuzzy_suggest(link_text: str, choices: dict[str, str]) -> list[dict[str, Any]]:
    if not link_text or not choices:
        return []
    matches = process.extract(link_text, choices, scorer=fuzz.WRatio, limit=_SUGGEST_LIMIT)
    return [{"uri": uri, "score": round(score / 100.0, 3)} for _label, score, uri in matches if score >= _SUGGEST_CUTOFF]


__all__ = ["GraphRouter"]
