"""GraphRouter — the MCP verbs over :class:`~a2kay.services.retrieval.Retrieval`.

All verbs read the derived index; none mutate the vault, and none open a file. The router
knows the wire — which arguments an agent may send and what shape comes back — while the
query itself, its keyset cursor, and the RapidFuzz suggestion pass on broken refs belong
to ``Retrieval``. Fuzzy matching lives there and only there; the resolver layer stays
exact-id per ADR 0006.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING, Annotated, Any

from page_tsv import Page
from pydantic import Field

from a2kay.core import uri as kay_uri
from a2kay.core.uri import canonical_id
from a2kay.routers import _base as verb
from a2kay.services.audit_middleware import audited
from a2kay.services.evidence_proposals import STATEMENT_KIND, EvidenceProposalStore
from a2kay.services.files.dropped import DROPPED_KIND, UNLINKED, unlinked_drops
from a2kay.services.files.identity import position_clashes
from a2kay.services.files.walk import entity_of, iter_indexable, read_document, unplaced
from a2kay.services.graph_indexer import ids_written_twice, missing_children, type_mismatches
from a2kay.services.graph_store import CONTAINED_IN
from a2kay.services.jobs.manifest import discover as discover_jobs
from a2kay.services.jobs.manifest import missing_kinds
from a2kay.services.retrieval import Retrieval
from a2kay.services.schema_suggestions import SchemaSuggestions
from a2kay.wire.models import (
    BrokenRefRow,
    EdgeRow,
    EntitySummary,
    MentionClusterRow,
    SchemaFindingRow,
    ValidateVaultReport,
    WalkEdge,
    WalkResult,
)

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.services.graph_store import GraphReads, GraphStore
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

    def __init__(
        self,
        *,
        graph: GraphStore,
        validation: ValidationService,
        vault: Path,
        retrieval: Retrieval | None = None,
        jobs_dir: Path | None = None,
        suggestions: SchemaSuggestions | None = None,
        proposals: EvidenceProposalStore | None = None,
    ) -> None:
        super().__init__()
        self._graph: GraphReads = graph  # reads only (architecture review 4)
        # Evidence proposals keep their own table in the graph file (evidence-verification
        # D1); the store over it is built by `app` and passed in (architecture review 4).
        self._proposals = proposals or EvidenceProposalStore(graph.connection())
        self._suggestions = suggestions or SchemaSuggestions(graph.connection())
        self._validation = validation
        self._vault = vault
        # For the `job_kinds_missing` finding (ADR 0037); `None` reports no jobs.
        self._jobs_dir = jobs_dir
        self._retrieval = retrieval or Retrieval(graph=graph)

    @verb.list_("source_uri", "edge_type", "origin", surfaces=_SPOKE)
    @audited("graph.backlinks")
    async def backlinks(
        self, *, type_: Annotated[str, Field(alias="type")], id_: Annotated[str, Field(alias="id")], origin: str | None = None
    ) -> list[dict[str, Any]]:
        uri = str(kay_uri.ref(type_, id_))
        edges = self._graph.backlinks(uri)
        if origin is not None:
            edges = [e for e in edges if e.origin == origin]
        # One row per (source, edge_type, origin): two spellings of this entity in one
        # note — `[[Acme]]`, `[[Acme Co]]` — are two stored references and one backlink.
        seen = dict.fromkeys((e.source_uri, e.edge_type, e.origin) for e in edges)
        return [{"source_uri": s, "edge_type": t, "origin": o} for s, t, o in seen]

    @verb.list_("source_uri", "link_text", "reason", "suggested_targets", surfaces=_SPOKE)
    @audited("graph.broken_refs")
    async def broken_refs(self) -> list[dict[str, Any]]:
        return self._retrieval.broken_refs()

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
        uri = str(kay_uri.ref(type_, id_))
        return [
            {"source_uri": n.uri, "type": n.type, "id": n.id, "title": n.title, "path": n.path}
            for n in self._graph.contains(uri, transitive=transitive)
        ]

    @verb.list_("target_uri", "edge_type", "origin", surfaces=_CLI)
    @audited("graph.contained_in")
    async def contained_in(
        self, *, type_: Annotated[str, Field(alias="type")], id_: Annotated[str, Field(alias="id")]
    ) -> list[dict[str, Any]]:
        uri = str(kay_uri.ref(type_, id_))
        return [
            {"target_uri": e.target_uri, "edge_type": e.edge_type, "origin": e.origin}
            for e in self._graph.outgoing(uri)
            if e.edge_type == CONTAINED_IN
        ]

    @verb.list_("source_type", "target_type", "sources", "of_type", "coverage", "mentions", "per_source", surfaces=_CLI)
    @audited("graph.mention_clusters")
    async def mention_clusters(self, *, min_sources: int = 5) -> list[MentionClusterRow]:
        """Report `(source type, target type)` pairs written in prose but never declared.

        The schema question the vault answers by itself: where authors keep naming
        something in a sentence, there is probably a field missing. A pair whose
        `coverage` is high and whose `per_source` is near 1 is a `1`/`0..1` relation
        with nowhere to live; the same coverage with several targets per source is
        just prose. Both numbers are returned and neither is scored — which of the
        two a cluster is, is a schema decision for a human.

        CLI-only and read-only: it never warns, never blocks, and writes nothing.
        """
        return [MentionClusterRow(**asdict(c)) for c in self._suggestions.mention_clusters(min_sources=min_sources)]

    @verb.read(surfaces=_SPOKE)
    @audited("graph.edges")
    async def edges(self, *, edge_type: str, source_type: str | None = None, limit: int = 500, cursor: str | None = None) -> Page[EdgeRow]:
        """One page of edges of ``edge_type``, optionally only from ``source_type`` nodes.

        The set read a job makes in place of one ``backlinks`` call per node (job-reads):
        every ``evidence`` edge of the vault is one call, not one per statement.
        """
        return self._retrieval.edges(edge_type=edge_type, source_type=source_type, limit=limit, cursor=cursor)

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
        start = str(kay_uri.ref(type_, id_))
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
                    walked = WalkEdge(source_uri=e.source_uri, target_uri=e.target_uri, edge_type=e.edge_type)
                    if walked not in edges_seen:  # two spellings of one link are one edge walked
                        edges_seen.append(walked)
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
        return self._retrieval.page(
            type_=type_,
            parent=parent,
            backlinks_of=backlinks_of,
            outgoing_of=outgoing_of,
            where=where,
            limit=limit,
            cursor=cursor,
            transitive=transitive,
        )

    @verb.read()
    @audited("graph.validate_vault")
    async def validate_vault(self) -> ValidateVaultReport:
        broken = self._graph.broken_refs()
        rows = [BrokenRefRow(source_uri=e.source_uri, link_text=e.text, reason="not_found") for e in broken]
        findings = self._validation.schema_consistency_findings()
        finding_rows = [SchemaFindingRow(type=f.type_, check=f.check, reason=f.reason, severity="warn") for f in findings]
        # An id written twice (ADR 0036): the name carries it, so a frontmatter copy is
        # flagged for removal, agreeing or not. The name wins (ADR 0032).
        for node, fm_id, path_id in ids_written_twice(self._graph.all_nodes(), self._validation.schema_for):
            disagree = "; they disagree" if canonical_id(fm_id) != canonical_id(path_id) else ""
            finding_rows.append(
                SchemaFindingRow(
                    type=node.type,
                    check="id_written_twice",
                    reason=f"{node.uri}: frontmatter_id={fm_id} name_id={path_id}{disagree} (the name wins)",
                    severity=self._validation.severity_for("id_written_twice", node.type),
                ),
            )
        # A required relation that names a kind is a child the entity contains (ADR 0027).
        for node, rel, child in missing_children(self._graph.all_nodes(), self._validation.schemas(), self._graph):
            finding_rows.append(
                SchemaFindingRow(
                    type=node.type,
                    check="required_relation",
                    reason=f"{node.uri}: missing:{rel} (no {child} inside it)",
                    severity=self._validation.severity_for("required_relation", node.type),
                ),
            )
        # A file that declares a kind but whose name fits none of that kind's patterns
        # is not an entity at all (ADR 0036). Without this it drops out silently.
        placed = {n.path for n in self._graph.all_nodes() if n.path}
        for rel, type_, pattern in unplaced(self._vault, self._validation.schemas(), placed):
            finding_rows.append(
                SchemaFindingRow(
                    type=type_,
                    check="unplaced_file",
                    reason=f"{rel}: declares type {type_} but its name fits no {type_} pattern ({pattern})",
                    severity=self._validation.severity_for("unplaced_file", type_),
                ),
            )
        # Declared-``type:``↔path-inferred type disagreements (okf-type-rename): the
        # path is authoritative, so a disagreeing frontmatter ``type`` is flagged for
        # cleanup (path wins). Absent ``type:`` is never a mismatch.
        for node, fm_type, path_type in type_mismatches(self._graph.all_nodes(), self._validation.schemas()):
            finding_rows.append(
                SchemaFindingRow(
                    type=path_type,
                    check="type_mismatch",
                    reason=f"{node.uri}: frontmatter_type={fm_type} path_type={path_type} (path wins)",
                    severity=self._validation.severity_for("type_mismatch", node.type),
                ),
            )
        # Two files sharing a `{n}` in one folder (ADR 0036). a2kay mints the highest
        # position plus one, so only a hand rename produces this; both entities stay
        # addressable by id, which is why it is reported and never blocks.
        located = [(n.type, n.path) for n in self._graph.all_nodes() if n.path]
        for type_, position, paths in position_clashes(located, self._validation.schemas()):
            finding_rows.append(
                SchemaFindingRow(
                    type=type_,
                    check="duplicate_position",
                    reason=f"{', '.join(paths)}: share position {position} in one folder",
                    severity=self._validation.severity_for("duplicate_position", type_),
                ),
            )
        # Files adopted from the drop folder that are still quarantined
        # (attachment-inbox). The sweep never links an adopted file to a real
        # entity, so without a check the drop folder would become a second
        # forgotten inbox. `info`, not `warn`: an unlinked file is a pending
        # decision for the user, not a defect in the vault.
        finding_rows.extend(
            SchemaFindingRow(
                type=DROPPED_KIND,
                check="unlinked_inbox",
                reason=f"{entry.path}: {entry.title} awaits triage (status={UNLINKED})",
                severity="info",
            )
            for entry in unlinked_drops(self._vault, self._graph, self._validation.schemas())
        )
        # A job that declares a kind this vault does not register never runs (ADR 0037).
        # `info`: the vault is valid; the job is waiting for a kind someone may add.
        registered = set(self._validation.schemas())
        for record in discover_jobs(self._jobs_dir) if self._jobs_dir is not None else ():
            missing = missing_kinds(record.meta, registered) if record.meta is not None else ()
            if missing:
                finding_rows.append(
                    SchemaFindingRow(
                        type="job",
                        check="job_kinds_missing",
                        reason=f"{record.path.name}: needs {', '.join(missing)}, not registered — the job is skipped",
                        severity="info",
                    ),
                )
        # Proposed evidence awaiting a decision (evidence-verification D4). `info`,
        # like `unlinked_inbox`: a pending proposal is a queue to drain, not a defect
        # — the vault is perfectly valid with statements that stay merely asserted.
        finding_rows.extend(
            SchemaFindingRow(
                type=STATEMENT_KIND,
                check="pending_evidence",
                reason=f"{p.statement_content!r} may be supported by {p.evidence_uri} ({p.reason})",
                severity="info",
            )
            for p in self._proposals.pending()
        )
        summary = {"broken_ref": len(broken)}
        for row in finding_rows:
            summary[row.check] = summary.get(row.check, 0) + 1
        return ValidateVaultReport(broken_refs=rows, schema_findings=finding_rows, summary=summary)

    @verb.read(surfaces=_CLI)
    @audited("graph.doctor")
    async def doctor(self) -> ValidateVaultReport:
        """Lint every file on disk with the rules a write applies (vault-doctor, CLI-only).

        The ``validate_vault`` report, plus each entity's ``validate_entity`` findings
        and a ``frontmatter_parse`` finding per file that does not parse. Data reaches
        the vault without a write — a hand edit, a migration, a pull — so this is how
        it is checked. Reads every file, which is why it is not on the agent surface.
        Writes nothing. ``a2kay doctor`` exits 1 on a warn or block finding.
        """
        report = await self.validate_vault()
        rows = list(report.schema_findings)
        schemas = self._validation.schemas()
        for path in iter_indexable(self._vault):
            rel = path.relative_to(self._vault).as_posix()
            doc = read_document(self._vault, rel)
            if doc is None:
                rows.append(
                    SchemaFindingRow(type="file", check="frontmatter_parse", reason=f"{rel}: frontmatter does not parse", severity="block")
                )
                continue
            entity = entity_of(rel, doc, schemas)
            if entity is None:
                continue
            result = self._validation.validate_entity(entity)
            rows.extend(
                SchemaFindingRow(type=entity.type, check=f.check, reason=f"{entity.uri}: {f.reason}", severity="warn")
                for f in result.warnings
            )
            rows.extend(
                SchemaFindingRow(type=entity.type, check=f.check, reason=f"{entity.uri}: {f.reason}", severity="block")
                for f in result.errors
            )
        summary = {"broken_ref": len(report.broken_refs)}
        for row in rows:
            summary[row.check] = summary.get(row.check, 0) + 1
        return ValidateVaultReport(broken_refs=report.broken_refs, schema_findings=rows, summary=summary)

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

    tools = (query, validate_vault, doctor, backlinks, broken_refs, contains, contained_in, walk, mention_clusters, pending, edges)


__all__ = ["GraphRouter"]
