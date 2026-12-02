"""GraphRouter — the MCP verbs over :class:`~a2kay.services.search.retrieval.Retrieval`.

All verbs read the derived index; none mutate the vault, and none open a file. The router
knows the wire — which arguments an agent may send and what shape comes back — while the
query itself, its keyset cursor, and the RapidFuzz suggestion pass on broken refs belong
to ``Retrieval``. Fuzzy matching lives there and only there; the resolver layer stays
exact-id per ADR 0006.
"""

from __future__ import annotations

import asyncio
import os
import re
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal, cast, overload

from async_scope import to_thread_joined
from lean_wire import is_empty
from page_tsv import Page
from pydantic import Field

from a2kay.core import lock_drift
from a2kay.core import uri as kay_uri
from a2kay.core.aspects import plugin_of, removed_keys
from a2kay.core.attachments import attachments_dir
from a2kay.core.call_context import base_visibility, current_call
from a2kay.core.sensitivity import FULL
from a2kay.core.typed_errors import A2KayError, InvalidArgumentError
from a2kay.core.uri import canonical_id
from a2kay.core.uri import parse as parse_uri
from a2kay.core.write_guard import WriteGuard
from a2kay.routers import _base as verb
from a2kay.routers import entity_batch, find_batch
from a2kay.services.audit.middleware import audited
from a2kay.services.consent import note_exposed, visibility_for
from a2kay.services.content_checks import EntityNames, content_findings, short_ref
from a2kay.services.files.walk import entity_of, iter_indexable, read_document, unplaced
from a2kay.services.gaps import gap_findings
from a2kay.services.graph.indexer import ids_written_twice, type_mismatches
from a2kay.services.graph.store import CONTAINED_IN
from a2kay.services.jobs.budgets import budget_findings
from a2kay.services.jobs.manifest import discover_all as discover_jobs
from a2kay.services.jobs.manifest import missing_kinds
from a2kay.services.schema_suggestions import SchemaSuggestions
from a2kay.services.search import embed, stages
from a2kay.services.search.retrieval import Retrieval
from a2kay.wire.models import (
    ActivityResult,
    BrokenRefRow,
    EdgeRow,
    FindBatchResult,
    FindPage,
    ItemRefusal,
    KindLinksResult,
    KindPair,
    MentionClusterRow,
    OverviewResult,
    RecentRow,
    SchemaFindingRow,
    Sensitive,
    ValidateVaultReport,
    WalkEdge,
    WalkResult,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from a2kay.core.entity import Entity
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import Edge, GraphReads, GraphStore
    from a2kay.services.jobs.budgets import BudgetStatus
    from a2kay.services.validation import ValidationService

_SUGGEST_LIMIT = 3
_SUGGEST_CUTOFF = 60.0  # 0..100 RapidFuzz score
#: A text page holds passages, so it is shorter than a list of rows (find-one-ranking).
_TEXT_LIMIT = 10
_LIST_LIMIT = 20
#: `recent`: the default page, and the most one call returns.
_RECENT_LIMIT = 25
_RECENT_MAX = 200
MAX_OVERVIEW = 500  # the owner's graph is a filtered view: never more entities than a canvas can draw

# CLI-only operator surface (lean-mcp-surface): `query` is the MCP read-path that
# folds these; they stay available to operators but leave the agent MCP surface.
_CLI: tuple[verb.Surface, ...] = ("cli",)

# CLI + internal-spoke surface: off the agent MCP surface (the freeze pins MCP only),
# but kept on the HTTP ``api`` surface so in-process loopback jobs (ADR-0029) can
# invoke these graph reads over the internal spoke (only LISTED-on-api verbs are
# mounted there — no hidden-route mode yet).
_SPOKE: tuple[verb.Surface, ...] = ("cli", "api")


class GraphRouter(verb.Router):
    """The links between entities: query and walk them, and check the vault for broken or pending ones."""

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
        guard: WriteGuard | None = None,
        budget_status: Callable[[], list[BudgetStatus]] = list,
    ) -> None:
        super().__init__()
        self._graph: GraphReads = graph  # reads only (architecture review 4)
        self._suggestions = suggestions or SchemaSuggestions(graph.connection(), graph.exclusive())
        self._validation = validation
        self._vault = vault
        # For the `job_kinds_missing` finding (ADR 0037); `None` reports no jobs.
        self._jobs_dir = jobs_dir
        self._budget_status = budget_status
        self._retrieval = retrieval or Retrieval(graph=graph)
        # The process-wide write guard: a cold text search builds the search sidecar first.
        self._guard = guard or WriteGuard()

    @verb.read(name="graph_backlinks", surfaces=_SPOKE)
    @audited("graph.backlinks")
    async def backlinks(
        self, *, type_: Annotated[str, Field(alias="type")], id_: Annotated[str, Field(alias="id")], origin: str | None = None
    ) -> list[dict[str, Any]]:
        """List the entities that link to one entity: one row per source, edge type and origin.

        `origin` keeps only the links of that origin. A withheld source is not listed.
        """
        uri = str(kay_uri.ref(type_, id_))
        edges = self._graph.backlinks(uri)
        if origin is not None:
            edges = [e for e in edges if e.origin == origin]
        # A job sees normal only (entity-sensitivity D6): a withheld source is not listed.
        visibility = base_visibility(current_call())
        levels = self._graph.levels([e.source_uri for e in edges])
        edges = [e for e in edges if visibility.admits(levels.get(e.source_uri, 0))]
        # One row per (source, edge_type, origin): two spellings of this entity in one
        # note — `[[Acme]]`, `[[Acme Co]]` — are two stored references and one backlink.
        seen = dict.fromkeys((e.source_uri, e.edge_type, e.origin) for e in edges)
        return [{"source_uri": s, "edge_type": t, "origin": o} for s, t, o in seen]

    @verb.read(name="graph_broken_refs", surfaces=_SPOKE)
    @audited("graph.broken_refs")
    async def broken_refs(self) -> list[dict[str, Any]]:
        """List the links whose target entity does not exist."""
        return self._retrieval.broken_refs(visibility=base_visibility(current_call()))

    @verb.read(name="graph_contains", surfaces=_SPOKE)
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
        or a ``list`` under a stage). Pass ``transitive=False`` for direct
        children only.
        """
        uri = str(kay_uri.ref(type_, id_))
        nodes = self._graph.contains(uri, transitive=transitive)
        # A withheld child is not listed (entity-sensitivity D6), as `backlinks` leaves out a withheld source.
        visibility = base_visibility(current_call())
        levels = self._graph.levels([n.uri for n in nodes])
        return [
            {"source_uri": n.uri, "type": n.type, "id": n.id, "title": n.title, "path": n.path}
            for n in nodes
            if visibility.admits(levels.get(n.uri, 0))
        ]

    @verb.read(name="graph_contained_in", surfaces=_SPOKE)
    @audited("graph.contained_in")
    async def contained_in(
        self, *, type_: Annotated[str, Field(alias="type")], id_: Annotated[str, Field(alias="id")]
    ) -> list[dict[str, Any]]:
        """List the containers one entity sits in (its `contained_in` edges)."""
        uri = str(kay_uri.ref(type_, id_))
        edges = [e for e in self._graph.outgoing(uri) if e.edge_type == CONTAINED_IN and e.target_uri is not None]
        visibility = base_visibility(current_call())
        targets = [e.target_uri for e in edges if e.target_uri is not None]
        levels = self._graph.levels(targets)
        return [
            {"target_uri": e.target_uri, "edge_type": e.edge_type, "origin": e.origin}
            for e in edges
            if e.target_uri is not None and visibility.admits(levels.get(e.target_uri, 0))
        ]

    @verb.read(name="graph_mention_clusters", surfaces=_CLI)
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
        found = await to_thread_joined(lambda: self._suggestions.mention_clusters(min_sources=min_sources))
        return [MentionClusterRow(**asdict(c)) for c in found]

    @verb.read(name="graph_edges", surfaces=_SPOKE)
    @audited("graph.edges")
    async def edges(self, *, edge_type: str, source_type: str | None = None, limit: int = 500, cursor: str | None = None) -> Page[EdgeRow]:
        """One page of edges of ``edge_type``, optionally only from ``source_type`` nodes.

        The set read a job makes in place of one ``backlinks`` call per node (job-reads):
        every ``evidence`` edge of the vault is one call, not one per statement.
        """
        visibility = base_visibility(current_call())
        return await to_thread_joined(
            lambda: self._retrieval.edges(edge_type=edge_type, source_type=source_type, limit=limit, cursor=cursor, visibility=visibility)
        )

    @verb.read(name="graph_recent", surfaces=_SPOKE)
    @audited("graph.recent")
    async def recent(
        self, *, type_: Annotated[str | list[str] | None, Field(alias="type")] = None, limit: int = _RECENT_LIMIT
    ) -> Page[RecentRow]:
        """The newest entities and edits across every kind, newest write first (ADR 0078).

        Each row says whether the entity is ``new`` (written once) or ``changed`` (written again),
        with its ``created`` and ``updated`` stamps. ``type`` keeps one kind or several. One page,
        at most ``limit`` rows (default 25, up to 200). A withheld entity is not listed.
        """
        kinds = [type_] if isinstance(type_, str) else (type_ or None)
        visibility = base_visibility(current_call())
        found = await to_thread_joined(
            lambda: self._graph.recent_nodes(limit=max(1, min(limit, _RECENT_MAX)), visibility=visibility, types=kinds)
        )
        return Page(
            items=[
                RecentRow(
                    ref=f"{n.type}/{n.id}",
                    type=n.type,
                    title=n.title,
                    change="new" if updated is None or updated == created else "changed",
                    created=created,
                    updated=updated,
                )
                for n, created, updated in found
            ]
        )

    @verb.read(name="graph_activity", surfaces=_SPOKE)
    @audited("graph.activity")
    async def activity(self) -> ActivityResult:
        """Entities per kind, and what happened per day over the last year and per month over all time, by each kind's own time.

        The owner dashboard's tiles, heatmap and growth chart. Not on MCP: an agent counts with `find`.
        """
        visibility = base_visibility(current_call())
        since = (datetime.now(UTC) - timedelta(days=366)).date().isoformat()
        found = await to_thread_joined(lambda: self._graph.activity(since=since, visibility=visibility))
        return ActivityResult(kinds=found.kinds, days=found.days, months=found.months)

    @verb.read(name="graph_overview", surfaces=_SPOKE)
    @audited("graph.overview")
    async def overview(
        self,
        *,
        kinds: list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        min_degree: int = 2,
        limit: int = 300,
    ) -> OverviewResult:
        """The most linked entities of the vault, as the owner's graph: a filtered view, never all of it.

        `kinds` keeps those kinds, `since` and `until` (days, "2026-01-31") keep what happened in between by each entity's own
        time, `min_degree` keeps entities with at least that many links. At most `limit` (500) entities, the most linked
        first; `truncated` says more passed. Shaped like `walk`, plus `dates` (the day each entity happened).
        Not on MCP: an agent follows links with `walk` and `find`.
        """
        visibility = base_visibility(current_call())
        capped = max(1, min(limit, MAX_OVERVIEW))
        want = None if is_empty(kinds) else kinds
        found = await to_thread_joined(
            lambda: self._graph.overview(
                kinds=want, since=since or None, until=until or None, min_degree=max(1, min_degree), limit=capped, visibility=visibility
            )
        )
        return OverviewResult(
            nodes=[n.uri for n in found.nodes],
            titles={n.uri: n.title for n in found.nodes},
            edges=[WalkEdge(source_uri=a, target_uri=b, edge_type=k) for a, b, k in found.edges],
            truncated=found.truncated,
            dates={n.uri: n.when for n in found.nodes if n.when},
        )

    @verb.read(name="graph_kind_links", surfaces=_SPOKE)
    @audited("graph.kind_links")
    async def kind_links(self, until: str | None = None) -> KindLinksResult:
        """How many references run between each pair of kinds: the owner's map of the vault, one node per kind.

        `alone` is, per kind, how many entities have no link at all. `until` ("2026-07-06") shows the vault as it was on
        that day: only entities of that day or before, and the links between them.

        Not on MCP: an agent follows links with `walk` and `find`.
        """
        visibility = base_visibility(current_call())
        day = until or None
        found, alone = await to_thread_joined(
            lambda: (self._graph.kind_links(visibility=visibility, until=day), self._graph.kind_alone(visibility=visibility, until=day))
        )
        ordered = sorted(found.items(), key=lambda item: (-item[1], item[0]))
        return KindLinksResult(links=[KindPair(source=a, target=b, count=n) for (a, b), n in ordered], alone=alone)

    @verb.read(name="graph_walk", surfaces=_SPOKE)
    @audited("graph.walk")
    async def walk(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        steps: int = 1,
        edge_filter: list[str] | None = None,
        limit: int = 300,
    ) -> WalkResult:
        """Walk the link graph from one entity, both directions, up to `steps` hops.

        `edge_filter` keeps only those edge types. Returns the entities reached and the edges walked; a
        withheld entity is not reached. At most `limit` entities are reached; `truncated` says more were met.
        """
        start = str(kay_uri.ref(type_, id_))
        visibility = base_visibility(current_call())
        # Reads run beside the event loop, not on it: a big hub's walk must not freeze every other request.
        return await to_thread_joined(lambda: self._walk(start, steps, edge_filter, limit, visibility))

    def _walk(self, start: str, steps: int, edge_filter: list[str] | None, limit: int, visibility: Visibility) -> WalkResult:
        visited: set[str] = {start}
        edges_seen: list[WalkEdge] = []
        seen_keys: set[tuple[str | None, str | None, str]] = set()
        frontier = [start]
        truncated = False
        for _ in range(max(1, steps)):
            next_frontier: list[str] = []
            for node_uri in frontier:
                reached = [
                    e
                    for e in [*self._graph.outgoing(node_uri), *self._graph.backlinks(node_uri)]
                    if not (edge_filter and e.edge_type not in edge_filter)
                ]
                ends = {end for e in reached if (end := e.target_uri if e.source_uri == node_uri else e.source_uri) is not None}
                levels = self._graph.levels(sorted(ends))  # one read for the node's whole neighbourhood
                for e in reached:
                    neighbor = e.target_uri if e.source_uri == node_uri else e.source_uri
                    if neighbor is None or not visibility.admits(levels.get(neighbor, 0)):
                        continue
                    if neighbor not in visited and len(visited) >= max(1, limit):
                        truncated = True
                        continue
                    key = (e.source_uri, e.target_uri, e.edge_type)
                    if key not in seen_keys:  # two spellings of one link are one edge walked
                        seen_keys.add(key)
                        edges_seen.append(WalkEdge(source_uri=e.source_uri, target_uri=e.target_uri, edge_type=e.edge_type))
                    if neighbor not in visited:
                        visited.add(neighbor)
                        next_frontier.append(neighbor)
            frontier = next_frontier
        named = self._graph.nodes_at_uris(sorted(visited), visibility=visibility)
        titles = {n.uri: n.title or n.id for n in named}
        return WalkResult(nodes=sorted(visited), titles=titles, edges=edges_seen, truncated=truncated)

    @overload
    async def query(
        self,
        *,
        text: str | list[str] | None = None,
        type_: Annotated[str | list[str] | None, Field(alias="type")] = None,
        parent: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        edge: str | None = None,
        where: dict[str, Any] | None = None,
        aspect: str | None = None,
        order: str | None = None,
        counts: list[str] | None = None,
        fields: list[str] | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        transitive: bool = True,
        sensitive: Sensitive | None = None,
        rows: Literal["full", "compact"] | None = None,
        queries: None = None,
    ) -> FindPage: ...
    @overload
    async def query(
        self,
        *,
        text: str | list[str] | None = None,
        type_: Annotated[str | list[str] | None, Field(alias="type")] = None,
        parent: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        edge: str | None = None,
        where: dict[str, Any] | None = None,
        aspect: str | None = None,
        order: str | None = None,
        counts: list[str] | None = None,
        fields: list[str] | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        transitive: bool = True,
        sensitive: Sensitive | None = None,
        rows: Literal["full", "compact"] | None = None,
        queries: list[dict[str, Any] | str],
    ) -> FindBatchResult: ...
    @verb.read(name="graph_query")
    @audited("graph.query")
    async def query(
        self,
        *,
        text: str | list[str] | None = None,
        type_: Annotated[str | list[str] | None, Field(alias="type")] = None,
        parent: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        edge: str | None = None,
        where: dict[str, Any] | None = None,
        aspect: str | None = None,
        order: str | None = None,
        counts: list[str] | None = None,
        fields: list[str] | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        transitive: bool = True,
        sensitive: Sensitive | None = None,
        rows: Literal["full", "compact"] | None = None,
        queries: list[dict[str, Any] | str] | None = None,
    ) -> FindPage | FindBatchResult:
        """Find entities by words, ids, kind, parent, links or field values. `text`: a question is ranked by meaning, names
        first; ids, dates, "quoted phrases" and one word are looked up whole. A row has no match when it is a name or
        text match (total counts those);
        partial (most words; missing names the rest) or related (close in meaning) say so. `text`
        may be a list: the question, then wider wordings. limit: 10 with text, else 20. A text row carries passages (the
        `section` `read` opens) and the other hits it links to (`edge`, dir in|out). `parent`, `backlinks_of`, `outgoing_of` take
        `type/id` or a name (`parent` "/": the roots); `edge` picks one link field. `where`: {"status": "open",
        "date>=": "2026-07"} or {"date": {">=": "2026-07", "<": "2026-09"}}; "@live" matches a status class; {"due":
        null} a missing field, {"due!=": null} a present one; undeclared names kinds lacking a field. `aspect` filters.
        `order` "-when": newest first. `counts` (["status"]) counts by each field; `fields` adds
        their values to each row; `rows` "compact" is ref, title, status (a text row adds match, missing). A text
        page may carry semantic off|partial: ranking is mostly keywords. An unknown kind, field or value is refused
        with valid ones; total 0 adds filter, the call as read. Private and restricted are left out (withheld counts);
        `sensitive` opts in.
        `queries`: ≤10 questions, text or object; compact rows; others are defaults.
        `items` is TSV: a header line, a row a line, cells escape \\t \\n \\r \\\\; a nested value is JSON.
        Columns: weak (related, ranked low; the page's weak counts every page), hits (matching passages),
        when_source created (no time field), children (it holds).
        """
        if queries is not None:
            sent = {"type": type_, "parent": parent, "backlinks_of": backlinks_of, "outgoing_of": outgoing_of, "edge": edge}
            sent |= {"where": where, "aspect": aspect, "order": order, "counts": counts, "fields": fields, "limit": limit}
            sent |= {"text": text, "cursor": cursor, "sensitive": sensitive, "rows": rows, "transitive": None if transitive else False}
            # An empty value is no default, but an empty `text` or `cursor` is refused: it is a mistake, not a choice.
            kept = {k: v for k, v in sent.items() if not is_empty(v) or (k in {"text", "cursor"} and v is not None)}
            return await self._ask_each(queries, kept)
        if limit is not None and limit < 0:
            msg = f"invalid_argument: limit {limit} is negative; 0 returns only the count"
            raise InvalidArgumentError(msg, details={"argument": "limit", "value": limit})
        # The background embedding pass waits while a find runs, the query's own embedding included (ADR 0073).
        with self._retrieval.finds.running(), stages.recording():
            visibility = await visibility_for(sensitive)
            texts = _phrasings(text)
            vectors: list[list[float] | None] = []
            if texts:
                # The index reads (the built marker, whether a vector is wanted) run in a thread, like the rest of the find (a2kay-6x01.48).
                wants = await self._retrieval.require_built(self._guard, texts)
                # Embed only a word text over embedded chunks, and off the loop: an id, date or
                # phrase is matched whole and never loads the model.
                for phrasing, wanted in zip(texts, wants, strict=True):
                    with stages.stage("embed"):
                        vectors.append(await to_thread_joined(lambda p=phrasing: embed.embed_query(p)) if wanted else None)
            page = await self._retrieval.page(
                schemas=self._validation.schemas(),
                text=texts[0] if texts else None,
                type_=type_,
                parent=parent,
                backlinks_of=backlinks_of,
                outgoing_of=outgoing_of,
                edge=edge,
                where=where,
                aspect=aspect,
                aspects=self._validation.aspects().keys(),
                order=order,
                counts=counts,
                fields=fields,
                limit=limit if limit is not None else (_TEXT_LIMIT if texts else _LIST_LIMIT),
                cursor=cursor,
                transitive=transitive,
                query_vector=vectors[0] if vectors else None,
                phrasings=texts[1:],
                phrasing_vectors=vectors[1:],
                compact=rows == "compact",
                visibility=visibility,
            )
            note_exposed([(row.ref, row.sensitivity) for row in page.items])
            return page

    async def _ask_each(self, queries: Sequence[object], defaults: Mapping[str, Any]) -> FindBatchResult:
        """``find(queries=…)``: each question an ordinary find of its own, one after another (the pipeline is
        async; the questions share the index and the embedder, so running them side by side buys nothing).
        A refused question refuses only itself."""
        results: list[FindPage | ItemRefusal] = []
        for ask in find_batch.plan(queries, defaults):
            await asyncio.sleep(0)  # a whole-word question never awaits: give the loop a turn between questions
            if ask.refusal is not None:
                results.append(_refusal(ask.refusal))
                continue
            try:
                results.append(cast("FindPage", await self.query(**ask.args)))
            except A2KayError as exc:
                results.append(_refusal(entity_batch.pointed(exc, f"queries[{ask.index}]")))
        return FindBatchResult(results=results)

    @verb.read(name="graph_validate_vault", surfaces=_SPOKE)
    @audited("graph.validate_vault")
    async def validate_vault(self) -> ValidateVaultReport:
        """Check the whole vault: links that resolve to nothing (``broken_refs``) and
        entities that disagree with their type's schema (``schema_findings``).
        """
        # A whole-vault walk: in a worker thread, or a vault of thousands holds the loop for seconds (a2kay-6x01.48).
        return await to_thread_joined(self._check_vault)

    def _broken_row(self, edge: Edge) -> BrokenRefRow:
        """A broken link as the report shows it: `ambiguous` with its candidates when several entities answer to the text."""
        _, candidates = self._graph.resolve(edge.text or "", "unknown")
        refs = sorted(uri.removeprefix("kay://entity/") for uri, _score in candidates)
        if refs:
            return BrokenRefRow(source_uri=edge.source_uri, link_text=edge.text, reason="ambiguous", candidates=refs)
        return BrokenRefRow(source_uri=edge.source_uri, link_text=edge.text, reason="not_found")

    def _check_vault(self) -> ValidateVaultReport:
        broken = self._graph.broken_refs()
        rows = [self._broken_row(e) for e in broken]
        findings = self._validation.schema_consistency_findings()
        finding_rows = [
            SchemaFindingRow(
                type=f.type_,
                check=f.check,
                reason=f.reason,
                severity=self._validation.severity_for(f.check, f.type_),
            )
            for f in findings
        ]
        # An id written twice (ADR 0036): the name carries it, so a frontmatter copy is
        # flagged for removal, agreeing or not. The name wins (ADR 0032).
        for node, fm_id, path_id in ids_written_twice(self._graph.all_nodes(visibility=FULL), self._validation.schema_for):
            disagree = "; they disagree" if canonical_id(fm_id) != canonical_id(path_id) else ""
            finding_rows.append(
                SchemaFindingRow(
                    type=node.type,
                    check="id_written_twice",
                    reason=f"{node.uri}: frontmatter_id={fm_id} name_id={path_id}{disagree} (the name wins)",
                    severity=self._validation.severity_for("id_written_twice", node.type),
                ),
            )
        # A file that declares a kind but whose name fits none of that kind's patterns
        # is not an entity at all (ADR 0036). Without this it drops out silently.
        placed = {n.path for n in self._graph.all_nodes(visibility=FULL) if n.path}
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
        for node, fm_type, path_type in type_mismatches(self._graph.all_nodes(visibility=FULL), self._validation.schemas()):
            finding_rows.append(
                SchemaFindingRow(
                    type=path_type,
                    check="type_mismatch",
                    reason=f"{node.uri}: frontmatter_type={fm_type} path_type={path_type} (path wins)",
                    severity=self._validation.severity_for("type_mismatch", node.type),
                ),
            )
        # A fact past its `expires` date (ontology-v2 D4): reported, never rewritten —
        # the stored status stays what the author last said.
        today = datetime.now(UTC).date().isoformat()
        finding_rows.extend(
            SchemaFindingRow(
                type=node.type,
                check="expired",
                reason=f"{node.uri}: expired on {expires[:10]}",
                severity=self._validation.severity_for("expired", node.type),
            )
            for node in self._graph.all_nodes(visibility=FULL)
            for expires in self._graph.props_for(node.uri).get("expires", [])
            if expires[:10] < today
        )
        # A link field naming no entity yet (a2kay-p0h0.70): kept on purpose, so a warning,
        # not a broken ref; listed so a name that never binds does not wait unseen.
        finding_rows.extend(
            SchemaFindingRow(
                type=parse_uri(e.source_uri).type,
                check="waiting_link",
                reason=f"{e.source_uri.removeprefix('kay://entity/')}: {e.edge_type} names {e.text!r}, which is no entity yet",
                severity=self._validation.severity_for("waiting_link", parse_uri(e.source_uri).type),
            )
            for e in self._graph.waiting_refs()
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
                        severity=self._validation.severity_for("job_kinds_missing", "job"),
                    ),
                )
        summary = {"broken_ref": len(broken)}
        for row in finding_rows:
            summary[row.check] = summary.get(row.check, 0) + 1
        return ValidateVaultReport(broken_refs=rows, schema_findings=finding_rows, summary=summary)

    @verb.read(name="graph_doctor", surfaces=_SPOKE)
    @audited("graph.doctor")
    async def doctor(self) -> ValidateVaultReport:
        """Lint every file on disk with the rules a write applies (vault-doctor, CLI-only).

        The ``validate_vault`` report, plus each entity's ``validate_entity`` findings (the
        content rules included), the cross-entity ones (a title, alias or body twice; a name
        hiding another), and a ``frontmatter_parse`` finding per file that does not parse. Data
        reaches the vault without a write — a hand edit, a migration, a pull — so this is how
        it is checked, by the same rules (ADR 0052). Reads every file, which is why it is not on the agent surface.
        Writes nothing. ``a2kay doctor`` exits 1 on a block or warn finding, except the work-down codes (ADR 0072).
        """
        report = await self.validate_vault()
        return await to_thread_joined(lambda: self._lint_every_file(report))

    def _lint_every_file(self, report: ValidateVaultReport) -> ValidateVaultReport:
        rows = list(report.schema_findings)
        schemas = self._validation.schemas()
        read: list[Entity] = []
        folders: dict[str, Path] = {}
        for path in iter_indexable(self._vault):
            rel = path.relative_to(self._vault).as_posix()
            doc = read_document(self._vault, rel)
            if doc is None:
                rows.append(
                    SchemaFindingRow(
                        type="file",
                        check="frontmatter_parse",
                        reason=f"{rel}: frontmatter does not parse",
                        severity=self._validation.severity_for("frontmatter_parse", "file"),
                    )
                )
                continue
            entity = entity_of(self._vault, rel, doc, schemas)
            if entity is None:
                continue
            read.append(entity)
            folders[short_ref(entity)] = attachments_dir(self._vault / rel)
        sits_in = {str(e.ref): e for e in read}
        names = EntityNames(read, schemas, folders, self._vault)  # the label rule reads the files walked, as a write reads the store
        missing: dict[str, dict[str, int]] = {}
        for entity in read:
            result = self._validation.validate_entity(entity, parent=sits_in.get(str(entity.parent)), names=names)
            for lacking in {f.field for f in result.errors if f.check == "required_field" and f.field}:
                held = missing.setdefault(entity.type, {})
                held[lacking] = held.get(lacking, 0) + 1
            rows.extend(
                SchemaFindingRow(
                    type=entity.type,
                    check=f.check,
                    reason=f"{entity.ref}: {f.reason}",
                    severity=self._validation.severity_for(f.check, entity.type),
                )
                for f in (*result.warnings, *result.errors)
            )
        rows.extend(self._removed_plugin_notes(read))
        rows.extend(budget_findings(self._budget_status()))
        # The cross-entity content rules (content-homes D3, ADR 0052): over the same entities.
        rows.extend(
            SchemaFindingRow(type=f.type, check=f.check, reason=f.reason, severity=self._validation.severity_for(f.check, f.type))
            for f in (*content_findings(read, schemas), *gap_findings(read, schemas))
        )
        summary = {"broken_ref": len(report.broken_refs)}
        for row in rows:
            summary[row.check] = summary.get(row.check, 0) + 1
        return ValidateVaultReport(
            broken_refs=report.broken_refs,
            schema_findings=rows,
            summary=summary,
            missing={k: dict(sorted(v.items())) for k, v in sorted(missing.items())},
            dependency_mismatches=self._dependency_mismatches(),
        )

    @staticmethod
    def _dependency_mismatches() -> list[str]:
        """The installed dists that differ from ``uv.lock``: the startup log's check (a2kay-spf5), reported by the doctor too.

        ``$A2KAY_LOCK_FILE`` names another lock, for a check made elsewhere than in a checkout.
        """
        named = os.environ.get("A2KAY_LOCK_FILE")
        drift = lock_drift.check(Path(named) if named else lock_drift.find_lock())
        return [f"{m.name}: installed {m.installed}, uv.lock pins {' or '.join(m.locked)}" for m in drift.mismatches]

    def _removed_plugin_notes(self, entities: Sequence[Entity]) -> list[SchemaFindingRow]:
        """One note per plugin that is gone but whose prefixed fields entities still hold (ADR 0042 item 11).

        The fields are kept as written, hidden from a plain read and refused as writes; the note says
        so once, however many entities hold them, and that reinstalling the plugin brings them back.
        """
        installed = self._validation.installed_plugins()
        if installed is None:
            return []
        kept: dict[str, tuple[set[str], set[str]]] = {}
        for entity in entities:
            for key in removed_keys(entity.fields, installed):
                fields, holders = kept.setdefault(plugin_of(key) or key, (set(), set()))
                fields.add(key)
                holders.add(str(entity.ref))
        return [
            SchemaFindingRow(
                type="plugin",
                check="plugin_not_installed",
                reason=(
                    f"{plugin}: not installed; {len(holders)} entit{'y' if len(holders) == 1 else 'ies'} keep its fields "
                    f"({', '.join(sorted(fields))}), hidden from a plain read and not writable until it is installed again"
                ),
                severity=self._validation.severity_for("plugin_not_installed", "plugin"),
            )
            for plugin, (fields, holders) in sorted(kept.items())
        ]

    @verb.read(name="graph_pending", surfaces=_SPOKE)
    @audited("graph.pending")
    async def pending(self) -> list[dict[str, Any]]:
        """The projection queue: uris of every entity holding an attachment whose projection is pending.

        The projection job's scheduled sweep enumerates it via ``ctx.graph.pending()`` (ADR 0054).
        Read-only, ordered by uri. Kept off the agent MCP surface (spoke/CLI only) — it is
        job/operator machinery, not an agent verb.
        """
        return [{"uri": u} for u in self._graph.pending()]


__all__ = ["GraphRouter"]


def _refusal(exc: A2KayError) -> ItemRefusal:
    """A question's refusal: the error its single find would have returned."""
    return ItemRefusal(code=exc.code, message=str(exc), hint=exc.hint, details=exc.details or None)


#: An upper-case OR between words: an agent's boolean, which text search does not have (a2kay-ba8o.27).
_READS_OR = re.compile(r"\S\s+OR\s+\S")


def _phrasings(text: str | list[str] | None) -> list[str]:
    """``text`` as its phrasings, the question first: stripped, blanks and repeats dropped.

    A ``text`` that is only blank is refused: it would page the whole vault as if no text were asked."""
    if text is None:
        return []
    raw = [text] if isinstance(text, str) else text
    out = list(dict.fromkeys(t.strip() for t in raw if t.strip()))
    for phrasing in out:
        if _READS_OR.search(phrasing) and '"' not in phrasing:
            msg = (
                f"invalid_argument: text {phrasing!r} reads OR as a word, there is no boolean OR; "
                'ask each side as its own question: find(queries=["Robin", "Sam"])'
            )
            raise InvalidArgumentError(msg, details={"argument": "text"})
    if raw and not out:
        msg = "invalid_argument: text is blank; give words to look for, or leave text out to list by kind, where or links"
        raise InvalidArgumentError(msg, details={"argument": "text"})
    return out
