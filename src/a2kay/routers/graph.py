"""GraphRouter — read-only queries over the derived graph index.

All verbs read the DuckDB sidecar; none mutate the vault. Broken-ref diagnosis
is enriched with RapidFuzz suggestions (the only place fuzzy matching lives —
the resolver layer stays exact-id per ADR 0006). ``proposed_edges`` reserves
the v0.2+ NER namespace and returns ``[]`` today.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any

from page_tsv import Page
from pydantic import Field
from rapidfuzz import fuzz, process

from a2kay.core import cursor as cursor_codec
from a2kay.core.audit_middleware import audited
from a2kay.core.inbox import INBOX_KIND, UNLINKED, unlinked_inbox_files
from a2kay.core.uri import STATEMENT_TYPE, EntityURI, canonical_id
from a2kay.routers import _base as verb
from a2kay.routers.entity import EntitySummary
from a2kay.routers.responses import BrokenRefRow, SchemaFindingRow, ValidateVaultReport, WalkEdge, WalkResult
from a2kay.services.graph_indexer import id_mismatches, type_mismatches

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.services.graph_store import GraphStore
    from a2kay.services.validation import ValidationService

_SUGGEST_LIMIT = 3
_SUGGEST_CUTOFF = 60.0  # 0..100 RapidFuzz score

# CLI-only operator surface (lean-mcp-surface): `query` is the MCP read-path that
# folds these; they stay available to operators but leave the agent MCP surface.
_CLI: tuple[str, ...] = ("cli",)

# CLI + internal-spoke surface: off the agent MCP surface (the freeze pins MCP only),
# but kept on the HTTP ``api`` surface so in-process loopback jobs (ADR-0029) can
# invoke these graph reads over the internal spoke (only LISTED-on-api verbs are
# mounted there — no hidden-route mode yet).
_SPOKE: tuple[str, ...] = ("cli", "api")


class GraphRouter(verb.Router):
    slug = "graph"

    def __init__(self, *, graph: GraphStore, validation: ValidationService, vault: Path) -> None:
        super().__init__()
        self._graph = graph
        self._validation = validation
        self._vault = vault

    @verb.list_("source_uri", "edge_type", "origin", surfaces=_SPOKE)
    @audited("graph.backlinks")
    async def backlinks(
        self, *, type_: Annotated[str, Field(alias="type")], id_: Annotated[str, Field(alias="id")], origin: str | None = None
    ) -> list[dict[str, Any]]:
        uri = f"kay://entity/{type_}/{id_}"
        edges = self._graph.backlinks(uri)
        if origin is not None:
            edges = [e for e in edges if e.origin == origin]
        return [{"source_uri": e.source_uri, "edge_type": e.edge_type, "origin": e.origin} for e in edges]

    @verb.list_("source_uri", "link_text", "reason", "suggested_targets", surfaces=_SPOKE)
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

    @verb.list_("source_uri", "type", "id", "title", "path", surfaces=_CLI)
    @audited("graph.contains")
    async def contains(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        transitive: bool = True,
    ) -> list[dict[str, Any]]:
        """Nested entities under ``(type, id)``, transitive by default (graph-index D-D).

        A top container reaches grandchildren through nested containers (a ``stage``,
        or a ``register`` under a stage). Pass ``transitive=False`` for direct
        children only.
        """
        uri = f"kay://entity/{type_}/{id_}"
        return [
            {"source_uri": n.uri, "type": n.type, "id": n.id, "title": n.title, "path": n.path}
            for n in self._graph.contains(uri, transitive=transitive)
        ]

    @verb.list_("target_uri", "edge_type", "origin", surfaces=_CLI)
    @audited("graph.contained_in")
    async def contained_in(
        self, *, type_: Annotated[str, Field(alias="type")], id_: Annotated[str, Field(alias="id")]
    ) -> list[dict[str, Any]]:
        uri = f"kay://entity/{type_}/{id_}"
        return [
            {"target_uri": e.target_uri, "edge_type": e.edge_type, "origin": e.origin}
            for e in self._graph.outgoing(uri)
            if e.edge_type == "contained_in"
        ]

    @verb.list_("source_type", "target_type", "sources", "of_type", "coverage", "mentions", "per_source", surfaces=_CLI)
    @audited("graph.mention_clusters")
    async def mention_clusters(self, *, min_sources: int = 5) -> list[dict[str, Any]]:
        """Report `(source type, target type)` pairs written in prose but never declared.

        The schema question the vault answers by itself: where authors keep naming
        something in a sentence, there is probably a field missing. A pair whose
        `coverage` is high and whose `per_source` is near 1 is a `1`/`0..1` relation
        with nowhere to live; the same coverage with several targets per source is
        just prose. Both numbers are returned and neither is scored — which of the
        two a cluster is, is a schema decision for a human.

        CLI-only and read-only: it never warns, never blocks, and writes nothing.
        """
        return self._graph.mention_clusters(min_sources=min_sources)

    @verb.read(surfaces=_SPOKE)
    @audited("graph.walk")
    async def walk(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        steps: int = 1,
        edge_filter: list[str] | None = None,
    ) -> WalkResult:
        start = f"kay://entity/{type_}/{id_}"
        visited: set[str] = {start}
        edges_seen: list[WalkEdge] = []
        frontier = [start]
        for _ in range(max(1, steps)):
            next_frontier: list[str] = []
            for node_uri in frontier:
                for e in [*self._graph.outgoing(node_uri), *self._graph.backlinks(node_uri)]:
                    if edge_filter and e.edge_type not in edge_filter:
                        continue
                    neighbor = e.target_uri if e.source_uri == node_uri else e.source_uri
                    if neighbor is None:
                        continue
                    edges_seen.append(WalkEdge(source_uri=e.source_uri, target_uri=e.target_uri, edge_type=e.edge_type))
                    if neighbor not in visited:
                        visited.add(neighbor)
                        next_frontier.append(neighbor)
            frontier = next_frontier
        return WalkResult(nodes=sorted(visited), edges=edges_seen)

    @verb.read()
    @audited("graph.query")
    async def query(
        self,
        *,
        type_: Annotated[str | None, Field(alias="type")] = None,
        parent: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        where: dict[str, str] | None = None,
        limit: int = 50,
        cursor: str | None = None,
        transitive: bool = True,
    ) -> Page[EntitySummary]:
        """Structured read over the graph — the MCP read-path (lean-mcp-surface D-1).

        Folds the operator read verbs into one safe, parameterized filter: ``type``
        (as ``list_``), ``parent`` (children, as ``contains``), ``backlinks_of``
        (edge sources, as ``backlinks``), and ``outgoing_of`` (edge targets, as
        ``contained_in``/``outgoing``). ``where`` filters on any field: a structural
        key (``type``/``id``/``title``/``path``/``projection_status``) filters on its
        node column, any other key filters generically via ``node_prop``
        (generic-node-properties); an unknown key simply matches nothing. Entity refs
        (``type/id``) in ``parent``/
        ``backlinks_of``/``outgoing_of`` resolve to node URIs. Returns a paginated
        ``Page[EntitySummary]``.

        ``parent`` rolls up **transitively** by default (graph-index D-D): a decision
        nested inside a stage is reachable from the top project/research. Pass
        ``transitive=False`` for direct children only.
        """
        parent_uri = _ref_to_uri(parent)
        backlinks_uri = _ref_to_uri(backlinks_of)
        outgoing_uri = _ref_to_uri(outgoing_of)
        # Fetch one extra row to decide whether a next page exists.
        nodes = self._graph.query_nodes(
            type_=type_,
            parent_uri=parent_uri,
            backlinks_of=backlinks_uri,
            outgoing_of=outgoing_uri,
            where=where,
            transitive=transitive,
            limit=limit + 1,
            after_uri=cursor_codec.decode(cursor),
        )
        has_more = len(nodes) > limit
        window = nodes[:limit]
        items = [EntitySummary(uri=n.uri, type=n.type, id=n.id, title=n.title, path=n.path or "") for n in window]
        next_cursor = cursor_codec.encode(window[-1].uri) if has_more and window else None
        return Page(items=items, next_cursor=next_cursor)

    @verb.read()
    @audited("graph.validate_vault")
    async def validate_vault(self) -> ValidateVaultReport:
        broken = self._graph.broken_refs()
        rows = [BrokenRefRow(source_uri=e.source_uri, link_text=e.target_name_text, reason="not_found") for e in broken]
        findings = self._validation.schema_consistency_findings()
        finding_rows = [SchemaFindingRow(type=f.type_, check=f.check, reason=f.reason, severity="warn") for f in findings]
        # Folder↔frontmatter id mismatches (ADR 0032): the folder/path id is
        # authoritative, so a disagreeing frontmatter id is flagged for cleanup.
        # Severity honors per-type overrides.
        for node, fm_id, path_id in id_mismatches(self._graph.all_nodes(), self._validation.schema_for, self._vault):
            finding_rows.append(
                SchemaFindingRow(
                    type=node.type,
                    check="id_mismatch",
                    reason=f"{node.uri}: frontmatter_id={fm_id} folder_id={path_id} (folder wins)",
                    severity=self._validation.severity_for("id_mismatch", node.type),
                ),
            )
        # Declared-``type:``↔path-inferred type disagreements (okf-type-rename): the
        # path is authoritative, so a disagreeing frontmatter ``type`` is flagged for
        # cleanup (path wins). Absent ``type:`` is never a mismatch. Mirrors id_mismatch.
        for node, fm_type, path_type in type_mismatches(self._graph.all_nodes(), self._validation.schemas(), self._vault):
            finding_rows.append(
                SchemaFindingRow(
                    type=path_type,
                    check="type_mismatch",
                    reason=f"{node.uri}: frontmatter_type={fm_type} path_type={path_type} (path wins)",
                    severity=self._validation.severity_for("type_mismatch", node.type),
                ),
            )
        # Files adopted from the drop folder that are still quarantined
        # (attachment-inbox). The sweep never links an adopted file to a real
        # entity, so without a check the drop folder would become a second
        # forgotten inbox. `info`, not `warn`: an unlinked file is a pending
        # decision for the user, not a defect in the vault.
        finding_rows.extend(
            SchemaFindingRow(
                type=INBOX_KIND,
                check="unlinked_inbox",
                reason=f"{entry.path}: {entry.title} awaits triage (status={UNLINKED})",
                severity="info",
            )
            for entry in unlinked_inbox_files(self._vault)
        )
        # Proposed evidence awaiting a decision (evidence-verification D4). `info`,
        # like `unlinked_inbox`: a pending proposal is a queue to drain, not a defect
        # — the vault is perfectly valid with statements that stay merely asserted.
        finding_rows.extend(
            SchemaFindingRow(
                type=STATEMENT_TYPE,
                check="pending_evidence",
                reason=f"{p.statement_content!r} may be supported by {p.evidence_uri} ({p.reason})",
                severity="info",
            )
            for p in self._graph.proposals.pending()
        )
        summary = {"broken_ref": len(broken)}
        for row in finding_rows:
            summary[row.check] = summary.get(row.check, 0) + 1
        return ValidateVaultReport(broken_refs=rows, schema_findings=finding_rows, summary=summary)

    @verb.list_("source_uri", "target_uri", "edge_type", surfaces=_CLI)
    @audited("graph.proposed_edges")
    async def proposed_edges(self) -> list[dict[str, Any]]:
        return []  # reserved for v0.2+ NER

    @verb.list_("uri", surfaces=_SPOKE)
    @audited("graph.pending")
    async def pending(self) -> list[dict[str, Any]]:
        """The projection queue: uris of every entity ``projection_status='pending'``.

        The narrow backstop-reachability verb (attachment-projection D-4): the
        scheduled sweep enumerates stuck-pending entities from inside a job via
        ``ctx.graph.pending()``. Read-only, ordered by uri. Kept off the agent MCP
        surface (spoke/CLI only) — it is job/operator machinery, not an agent verb.
        """
        return [{"uri": u} for u in self._graph.pending()]

    tools = (query, validate_vault, backlinks, broken_refs, contains, contained_in, walk, proposed_edges, pending)


def _ref_to_uri(ref: str | None) -> str | None:
    """Resolve a ``type/id`` entity ref to its canonical node URI, or ``None``.

    Mirrors how the graph verbs build ``kay://entity/{type}/{id}`` URIs, but the id
    is canonicalized (padding-insensitive) so ``project/0136`` and ``project/136``
    both bind the same node. A ref lacking a ``type/id`` shape raises ``URIError``
    from :func:`EntityURI`, surfacing as an input error.
    """
    if ref is None:
        return None
    type_, _, id_ = ref.partition("/")
    return str(EntityURI(type=type_, id=canonical_id(id_)))


def _fuzzy_suggest(link_text: str, choices: dict[str, str]) -> list[dict[str, Any]]:
    if not link_text or not choices:
        return []
    # rapidfuzz ships `WRatio` as an overloaded function, and its own `_Scorer`
    # protocol accepts only a plain callable — no checker can match an overload set
    # against it. The call is rapidfuzz's documented shape; covered by the router tests.
    matches = process.extract(  # pyrefly: ignore[no-matching-overload]
        link_text, choices, scorer=fuzz.WRatio, limit=_SUGGEST_LIMIT
    )
    return [{"uri": uri, "score": round(score / 100.0, 3)} for _label, score, uri in matches if score >= _SUGGEST_CUTOFF]


__all__ = ["GraphRouter"]
