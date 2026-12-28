"""``Retrieval`` — the metadata read path, which never opens a file.

The other half of the split :class:`~a2kay.services.entity.store.EntityStore` makes. The
store opens documents; this answers every question the derived indexes already hold, and
opening a file to answer one of them is the defect it exists to remove.

``entity.list`` is the case that named it. Every field it returned — uri, type, id, title,
path — is a ``node`` column, and it was answering by walking every ``.md`` in the vault
and parsing the frontmatter of each row it kept: O(vault) disk reads and YAML parses for a
query the index answers with one statement. That verb is now gone — ``graph.query`` took
the same rows with filters the narrower spelling never offered (a2kay-641.5).

**What moved here from the routers.** The graph and search stores themselves (a router
held both), cursor encoding (a wire module encoding a database key), and the RapidFuzz
suggestion pass on broken refs. Each is retrieval policy that happened to be written
where the verb was.

**Why it returns ``EntitySummary``** rather than an abstraction of its own. The summary is
exactly one index row: five node columns, no document. It lives in ``a2kay.wire`` because
the MCP surface wants the same five fields, not because retrieval borrowed the wire's
shape. When the two diverge, the divergence belongs in the router — a projection to a
different contract for a different reader, which AGENTS.md §2 already names.

It holds no vault root, and that is the invariant: a module with no path cannot read a
file by accident.

The parts are the submodules: ``plan`` (arguments checked and compiled), ``rank`` (the match types and the page cut from
them), ``text`` (the exact tiers and the question's head), ``rows`` (the rows of a page) and ``build`` (the build of a cold
index).
"""

from __future__ import annotations

import asyncio
import json
from collections import OrderedDict
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING

from async_scope import to_thread_joined
from page_tsv import Page

from a2kay.core import cursor as cursor_codec
from a2kay.core.sensitivity import PRIVATE
from a2kay.core.typed_errors import IndexBuildingError, InvalidArgumentError
from a2kay.services.addressing import ref_of
from a2kay.services.graph.store import FacetOn
from a2kay.services.query_filter import class_skipped_fields, echo_where, filtered_fields
from a2kay.services.search.find_gate import FindGate
from a2kay.services.search.retrieval.build import SearchBuild
from a2kay.services.search.retrieval.plan import plan_find, restore
from a2kay.services.search.retrieval.plan import ref_to_uri as ref_to_uri
from a2kay.services.search.retrieval.rank import (
    Tier as Tier,
)
from a2kay.services.search.retrieval.rank import (
    blend,
    carried_head,
    cut_window,
    filled,
    fills,
    lead_with_a_match,
    partial_first,
)
from a2kay.services.search.retrieval.rows import (
    NEIGHBOUR_ROWS as NEIGHBOUR_ROWS,
)
from a2kay.services.search.retrieval.rows import (
    PASSAGE_CHARS as PASSAGE_CHARS,
)
from a2kay.services.search.retrieval.rows import (
    Rows,
    blind_guesses,
    how_matched,
    miss_note,
    named_row,
)
from a2kay.services.search.retrieval.text import TextRanker
from a2kay.services.suggest import closest
from a2kay.wire.models import EdgeRow, FindPage, NameGuess, SearchHit

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

    from a2kay.core.schema import EntityType
    from a2kay.core.sensitivity import Visibility
    from a2kay.core.writes.write_guard import WriteGuard
    from a2kay.services.graph.store import GraphReads, Node
    from a2kay.services.indexes import IndexSet
    from a2kay.services.query_filter import QueryShape
    from a2kay.services.search.index import SearchStore
    from a2kay.services.search.query import Hit, Results
    from a2kay.services.search.retrieval.plan import Front, Plan, Scope
    from a2kay.services.search.retrieval.rank import Match, Ranked
    from a2kay.wire.models import SearchMode

#: More kinds than any ontology declares: counting entities by kind lists every kind.
_EVERY_KIND = 10_000
#: How many questions' heads a service keeps for paging: a few agents each paging a handful of questions.
_HEADS_KEPT = 256


class Retrieval:
    """The reads that add something to the graph: paging, suggestions, search.

    Not every read. A caller that needs a node, an edge list or a containment walk asks
    the store through :class:`~a2kay.services.graph.store.GraphReads` directly; routing
    those through here would make this a pass-through with a method per query
    (architecture review candidate 4). What lives here earns its place: keyset cursors
    over a listing, fuzzy suggestions on a broken reference, and the cold search index.
    """

    def __init__(self, *, graph: GraphReads, search: SearchStore | None = None, indexes: IndexSet | None = None) -> None:
        self._graph = graph
        self._search = search
        # Needed only to build a cold search index on first use. `IndexSet` owns that
        # decision so there is not a third place that knows how to build one.
        self._indexes = indexes
        self._builder = SearchBuild(search, indexes)
        self._render = Rows(graph)
        self._text = TextRanker(graph, search)
        #: The finds running, which the background embedding pass waits out (ADR 0073).
        self.finds = FindGate()
        #: The ranked head of each recent text question by token, which its cursors carry in place of the head
        #: itself (a2kay-ba8o.56). A cursor whose head left (restart, eviction) ranks the question again.
        self._heads: OrderedDict[str, list[str]] = OrderedDict()
        #: Per head token, the related refs the reranker rated under the floor (a2kay-ba8o.61).
        self._weak_heads: dict[str, frozenset[str]] = {}
        #: The position each page's cursor stands for, by the short token the cursor carries (a2kay-6cwt.24).
        self._cursors = cursor_codec.HeldCursors()

    # --- paged node queries -----------------------------------------------

    def _remember(self, refs: list[str], weak: frozenset[str] = frozenset()) -> str:
        """Keep a question's head (and which of its related rows are weak) and return its token: what a cursor carries for it."""
        token = cursor_codec.fingerprint(refs)
        self._heads[token] = refs
        self._weak_heads[token] = weak
        self._heads.move_to_end(token)
        while len(self._heads) > _HEADS_KEPT:
            gone, _ = self._heads.popitem(last=False)
            self._weak_heads.pop(gone, None)
        return token

    def _carried_weak(self, after: tuple[object, str] | None) -> frozenset[str]:
        """The weak related refs of the head a cursor stands for (none when it carries the head whole or the head left)."""
        carried = carried_head(after)
        return self._weak_heads.get(carried, frozenset()) if isinstance(carried, str) else frozenset()

    def _carried(self, after: tuple[object, str] | None) -> list[str] | None:
        """The head a question's cursor stands for: kept here, or carried whole by a cursor minted before tokens;
        ``None`` on the first page, or when the head left and the question ranks again."""
        carried = carried_head(after)
        return self._heads.get(carried) if isinstance(carried, str) else carried

    async def page(
        self,
        *,
        schemas: Mapping[str, EntityType],
        text: str | None = None,
        type_: str | list[str] | None = None,
        parent: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        edge: str | None = None,
        where: Mapping[str, object] | None = None,
        aspect: str | None = None,
        aspects: Collection[str] = (),
        order: str | None = None,
        counts: Sequence[str] | None = None,
        fields: Sequence[str] | None = None,
        limit: int = 10,
        cursor: str | None = None,
        transitive: bool = True,
        query_vector: list[float] | None = None,
        phrasings: Sequence[str] = (),
        phrasing_vectors: Sequence[list[float] | None] = (),
        compact: bool = False,
        visibility: Visibility,
    ) -> FindPage:
        """One page of entities, with the total match count and, with ``counts``, one breakdown per field.
        ``compact`` rows are ref, title and status alone; the page is the same.

        ``type``, every ``where`` key and value, ``edge``, ``order`` and every ``counts`` field are
        checked against ``schemas`` first (``aspect`` against the ``aspects`` there are; 04-loud-closed-world) and typed by it
        (02-time-and-order); the addressing arguments take a ref or a name. With ``text``
        the filters narrow the candidates before the text is ranked (vault-search). The
        cursor is bound to the query that minted it.

        Only what ``visibility`` admits is matched, counted or ranked; an addressing
        argument naming a withheld entity is refused, and below private the private matches
        left out are counted as ``withheld`` (entity-sensitivity D7, D8).
        """

        def first_hop() -> tuple[Plan, FindPage | None, Front | None]:
            """Everything up to the head, in one thread: the plan, then the list page or the exact tiers (a2kay-6x01.48)."""
            p = plan_find(
                self._graph,
                self._cursors,
                schemas=schemas,
                text=text,
                type_=type_,
                parent=parent,
                backlinks_of=backlinks_of,
                outgoing_of=outgoing_of,
                edge=edge,
                where=where,
                aspect=aspect,
                aspects=aspects,
                order=order,
                counts=counts,
                fields=fields,
                transitive=transitive,
                phrasings=phrasings,
                limit=limit,
                compact=compact,
                cursor=cursor,
                visibility=visibility,
            )
            if not p.text:
                return p, self._finish(p, self._list_page(p)), None
            return p, None, None if order is not None else self._front(p, query_vector)

        # Every read of the graph and the index runs in a worker thread: the loop stays free to answer. A find is
        # a handful of hops (plan and exact tiers; the head; the rows), not one per query.
        p, done, front = await to_thread_joined(first_hop)
        if done is not None:
            return done
        if front is None:
            return await to_thread_joined(lambda: self._finish(p, self._ordered_text_page(p, query_vector)))
        return await self._text_page(p, front, [query_vector, *phrasing_vectors])

    def _finish(self, p: Plan, found: FindPage) -> FindPage:
        """``found`` with what the query adds beside its rows: the kinds a filter left out whole, an echo of a miss, and the
        state of the text search (dense leg, reranker)."""
        undeclared = self._undeclared(p.shape, p.where, replace(p.scope, predicates=p.predicates[len(p.matched) :]))
        echo = None
        if found.total == 0:
            echo = {
                "text": p.text or None,
                "type": p.types,
                "parent": ref_of(p.parent_uri) if p.parent_uri is not None else None,
                "backlinks_of": ref_of(p.backlinks_uri) if p.backlinks_uri is not None else None,
                "outgoing_of": ref_of(p.outgoing_uri) if p.outgoing_uri is not None else None,
                "edge": p.edge_type,
                "where": echo_where(p.where, p.matched) or None,
                "aspect": p.aspect,
            }
            echo = {k: v for k, v in echo.items() if v is not None}
        semantic = self._search.semantic() if p.text and self._search is not None else None
        warming = None
        if p.text:
            from a2kay.services.search import fuzzy  # noqa: PLC0415 — pulls the search stack; not every Retrieval wants it

            warming = "off" if fuzzy.SETTINGS.rerank is None else "warming" if fuzzy.rerank_warming() else None
        return found.model_copy(update={"undeclared": undeclared or None, "filter": echo or None, "semantic": semantic, "rerank": warming})

    def _mint_after(self, rows: Sequence[tuple[Node, object]], limit: int, print_: str) -> str | None:
        """The cursor after the page's last row when ``rows`` (one more than ``limit`` were read) holds more."""
        window = rows[:limit]
        if len(rows) <= limit or not window:
            return None
        last, value = window[-1]
        return self._cursors.mint(value.isoformat() if isinstance(value, datetime) else value, last.uri, print_)

    def _list_page(self, p: Plan) -> FindPage:
        """``find`` without ``text``: the filtered entities in ``sort`` order, by keyset."""
        scope, limit = p.scope, p.limit
        visibility = scope.visibility
        rows, total = scope.page(self._graph, sort=p.sort, limit=limit + 1, after=restore(p.after, p.sort))
        next_cursor = self._mint_after(rows, limit, p.query_print)
        items = self._render.rows([n for n, _ in rows[:limit]], p.schemas, visibility, columns=p.columns, compact=p.compact)
        counts_page = self._render.counts(p.counts_on, scope)
        withheld = None
        if not visibility.admits("private"):
            withheld = len(scope.counting(PRIVATE).matching(self._graph)) - total or None
        return FindPage(items=items, next_cursor=next_cursor, total=total, counts=counts_page, withheld=withheld)

    def _undeclared(self, shape: QueryShape, where: Mapping[str, object] | None, unfiltered: Scope) -> dict[str, list[str]]:
        """Per field ``where`` needs held, the kinds in scope that do not declare it and have
        entities ``unfiltered`` (the query without its ``where``) admits: the kinds the filter
        left out whole, which an empty or short page would otherwise not say."""
        lacking = {name: kinds for name in filtered_fields(where) if (kinds := shape.lacking(name))}
        for name, kinds in class_skipped_fields(shape, where).items():
            lacking[name] = sorted({*lacking.get(name, []), *kinds})
        if not lacking:
            return {}
        held = {kind for kind, count in unfiltered.facet(self._graph, FacetOn("type", "column"), limit=_EVERY_KIND) if kind and count}
        return {name: present for name, kinds in lacking.items() if (present := [k for k in kinds if k in held])}

    async def _ranked_head(
        self, p: Plan, base: Ranked, allowed: set[str] | None, vectors: Sequence[list[float] | None]
    ) -> tuple[Match, ...]:
        """A question's head: ranked (and reranked) on the first page, carried in the cursor after it, so a later page never
        reranks (a2kay-t053)."""
        text, after, vis = p.text, p.after, p.scope.visibility
        carried = self._carried(after)
        if carried is None:
            head = await to_thread_joined(
                lambda: self._head(text, p.phrasings, vectors, p.schemas, base=base, allowed=allowed, visibility=vis)
            )
        else:
            head = await to_thread_joined(
                lambda: self._text.restore_head(carried, base, vectors[0], allowed, vis, weak=self._carried_weak(after))
            )
        if not base.matches:
            head = await to_thread_joined(lambda: partial_first(self._text.partial(text, allowed, vis), head))
        return lead_with_a_match(head, base, p.limit) if carried is None else head

    async def _text_page(self, p: Plan, front: Front, vectors: Sequence[list[float] | None]) -> FindPage:
        """``find(text=…)``: name, text and related rows, one per entity, over the filtered set.

        ``text`` alone decides the name and text tiers and the total; ``phrasings`` (the
        caller's other wordings of it) only widen the related tier. Every field of the page
        is read off one frozen :class:`Ranked` (the exact tiers) and the :class:`Window`
        cut from it: nothing is counted at one moment and listed at another.
        """
        from a2kay.services.search import stages  # noqa: PLC0415 — pulls the search stack; not every Retrieval wants it

        assert self._search is not None  # noqa: S101 — `_front` checked
        search, text, after, vis = self._search, p.text, p.after, p.scope.visibility
        base, allowed, found, counts_page = front
        withheld = base.withheld if not vis.admits("private") else 0
        question = fills(base, found) if after is None else filled(after)
        # One word that matches nothing is a name that is not here: rows only close in meaning would read as answers (a2kay-ba8o.7).
        name_miss = found.lookup and not base.matches
        question = question and not name_miss
        multi_miss = not found.lookup and not found.exact_only and not base.matches and after is None
        related = 0
        weak = 0
        if question:
            head = await self._ranked_head(p, base, allowed, vectors)
            related = sum(1 for m in head if m.tier == "related")
            weak = sum(1 for m in head if m.weak)
            token = self._remember([ref_of(m.uri) for m in head], frozenset(ref_of(m.uri) for m in head if m.weak))
            win = cut_window(blend(base, head), after=after, limit=p.limit, fills=True, head=token)
        else:
            win = cut_window(base, after=after, limit=p.limit, fills=False)

        def rows() -> FindPage:
            with stages.stage("enrich"):
                return enriched()

        def enriched() -> FindPage:
            nodes_by_uri = {n.uri: n for n in self._graph.nodes_at_uris([m.uri for m in win.matches], visibility=vis)}
            nodes = [nodes_by_uri[m.uri] for m in win.matches if m.uri in nodes_by_uri]
            shown = (
                how_matched(win.matches)
                if p.compact
                else self._render.shown(
                    search, nodes, {m.uri: m for m in win.matches}, found.patterns, vis, text=text, in_results=base.by_uri()
                )
            )
            # A match deleted since the exact tiers were read is no row, and no match in the total either: the page
            # never counts more than it can show (a find is several hops, so a write can land between them).
            gone = sum(1 for m in win.matches if m.uri not in nodes_by_uri)
            guesses: list[NameGuess] = self._text.names_near(text, vis) if name_miss else []
            words: dict[str, int] = self._text.word_counts(text, allowed, vis) if multi_miss else {}
            rows = [
                *(named_row(ref, title) for ref, title in base.named if after is None),
                *self._render.rows(nodes, p.schemas, vis, shown, columns=p.columns, compact=p.compact),
            ]
            blind = blind_guesses(words, rows)
            return self._finish(
                p,
                FindPage(
                    items=[] if blind else rows,
                    next_cursor=None if blind or win.after is None else self._cursors.mint(*win.after, p.query_print),
                    total=len(base.matches) + len(base.named) - gone,
                    related=None if blind else related or None,
                    weak=None if blind else weak or None,
                    counts=counts_page,
                    withheld=withheld or None,
                    withheld_kinds=dict(base.withheld_kinds) if withheld and base.withheld_kinds else None,
                    note=miss_note(text, guesses, words, rows=bool(win.matches) and not blind) if name_miss or multi_miss else None,
                    did_you_mean=guesses or None,
                    words=words or None,
                ),
            )

        return await to_thread_joined(rows)

    def _front(self, p: Plan, vector: list[float] | None) -> Front:
        """The exact tiers of a text find and the counts over them: what its total is read off."""
        if self._search is None:
            msg = "search is not configured for this instance"
            raise RuntimeError(msg)
        ranked, allowed, tiers = self._text.exact(p.text, p.scope, vector)
        return ranked, allowed, tiers, self._render.counts(p.counts_on, p.scope.within(ranked.uris()))

    def _ordered_text_page(self, p: Plan, vector: list[float] | None) -> FindPage:
        """``find(text=…, order=…)``: the exact rows sorted by a field, the structured keyset, over them only."""
        assert self._search is not None  # noqa: S101 — `_front` checked
        vis, limit = p.scope.visibility, p.limit
        base, _, found = self._text.exact(p.text, p.scope, vector)
        exact = p.scope.within(base.uris())
        counts_page = self._render.counts(p.counts_on, exact)
        withheld = base.withheld if not vis.admits("private") else 0
        rows, total = exact.page(self._graph, sort=p.sort, limit=limit + 1, after=restore(p.after, p.sort))
        next_cursor = self._mint_after(rows, limit, p.query_print)
        nodes = [n for n, _ in rows[:limit]]
        evidence = (
            how_matched(base.by_uri().values())
            if p.compact
            else self._render.shown(self._search, nodes, base.by_uri(), found.patterns, vis, text=p.text)
        )
        items = self._render.rows(nodes, p.schemas, vis, evidence, columns=p.columns, compact=p.compact)
        return FindPage(items=items, next_cursor=next_cursor, total=total, counts=counts_page, withheld=withheld or None)

    def _head(
        self,
        text: str,
        phrasings: Sequence[str],
        vectors: Sequence[list[float] | None],
        schemas: Mapping[str, EntityType],
        *,
        base: Ranked,
        allowed: set[str] | None,
        visibility: Visibility,
    ) -> tuple[Match, ...]:
        """A question's head: the top entities after the name rows, `text` and `related`
        alike, best first (:meth:`TextRanker.head`)."""
        return self._text.head(text, phrasings, vectors, schemas, base=base, allowed=allowed, visibility=visibility)

    def edges(
        self, *, edge_type: str, source_type: str | None = None, limit: int = 500, cursor: str | None = None, visibility: Visibility
    ) -> Page[EdgeRow]:
        """One page of edges of ``edge_type`` — the set read a job makes instead of one
        ``backlinks`` call per node. The cursor is the last edge's ``(source_uri, key)``.

        An edge with an end ``visibility`` does not admit is left out of the page (its text
        is what the withheld entity wrote, or names it) — in the store, before the page is
        cut, so a page with a cursor is never empty."""
        edges = self._graph.edges_of_type(
            edge_type, source_type=source_type, limit=limit + 1, after=_edge_key(cursor), visibility=visibility
        )
        window = edges[:limit]
        next_cursor = cursor_codec.encode(json.dumps([window[-1].source_uri, window[-1].key])) if len(edges) > limit and window else None
        items = [
            EdgeRow(source_uri=e.source_uri, edge_type=e.edge_type, target_uri=e.target_uri, text=e.text, origin=e.origin) for e in window
        ]
        return Page(items=items, next_cursor=next_cursor)

    # --- diagnosis ---------------------------------------------------------

    def broken_refs(self, *, visibility: Visibility) -> list[dict[str, object]]:
        """Unresolved links, each with up to three fuzzy suggestions.

        The only place fuzzy matching lives — the resolver layer stays exact-id per
        ADR 0006 and ADR 0030, so a suggestion is something a human reads, never
        something a2kay binds on. Only links written by, and suggestions of, entities
        ``visibility`` admits.
        """
        choices = {n.uri: (n.title or n.id) for n in self._graph.all_nodes(visibility=visibility)}
        return [
            {
                "source_uri": edge.source_uri,
                "link_text": edge.text,
                "reason": "not_found",
                "suggested_targets": self.suggest(edge.text, choices),
            }
            for edge in self._graph.broken_refs_seen(visibility=visibility)
        ]

    @staticmethod
    def suggest(link_text: str, choices: dict[str, str]) -> list[dict[str, object]]:
        return [{"uri": uri, "score": score} for uri, score in closest(link_text, choices)]

    # --- search ------------------------------------------------------------

    async def ensure_search(self, guard: WriteGuard) -> None:
        """Build a cold search index off the event loop, serialized with every write.

        The write guard, not the write scope: the scope refuses a read verb, and a build
        touches no vault path, so there would be nothing to commit. The build runs on its
        own cursor in one transaction, so reads on the loop keep being served meanwhile.
        A warm index costs one marker read here. Call it before :meth:`search`.

        Only a caller that may wait calls this: serve's startup stage and warm-up service, the
        ``search`` verb. ``find`` does not: it asks :meth:`require_built`, which refuses.
        """
        task = await self._start_build(guard)
        if task is not None:
            await asyncio.shield(task)

    async def require_built(self, guard: WriteGuard, texts: Sequence[str] = ()) -> list[bool]:
        """Refuse a text ``find`` while the search index is not built, at once (a2kay-6x01.32).

        The build, minutes on a large vault, is started here if nothing has (stdio and a one-shot
        process have no startup stage) and never waited for: an agent whose client times out would
        queue its retry behind the same build. The refusal names how far the build is.

        Returns, for each of ``texts``, whether it needs embedding (:meth:`wants_vector`): asked in the same worker
        thread as the built marker, one hop for both."""

        def look() -> tuple[bool, list[bool]]:
            cold = self._search is not None and self._indexes is not None and not self._search.is_built()
            return cold, [self.wants_vector(t) for t in texts]

        cold, wants = await to_thread_joined(look)
        if not cold or self._builder.begin(guard) is None:
            return wants
        done, total = self._builder.progress or (0, 0)
        details: dict[str, object] = {"stage": "indexing"}
        progress = "starting"
        if total:
            details |= {"done": done, "total": total}
            progress = f"{done} of {total} files"
        msg = f"index_building: the text index is being built ({progress}); structured find works now (type, where, parent, backlinks_of)"
        raise IndexBuildingError(msg, details=details)

    async def _start_build(self, guard: WriteGuard) -> asyncio.Task[None] | None:
        """The build of a cold index, begun if no one has begun it; ``None`` when there is nothing to build.
        The built marker is read in a thread; the task is made on the loop."""
        if self._search is None or self._indexes is None or await to_thread_joined(self._search.is_built):
            return None
        return self._builder.begin(guard)

    async def settle(self) -> None:
        """The running build, stopped before the stores close (a2kay-6x01.38); see :meth:`SearchBuild.settle`."""
        await self._builder.settle()

    def text_ready(self) -> bool:
        """Whether :meth:`search` can be asked now without building anything: a configured, built index.
        A write cannot build one (it holds the write scope), so it asks this first (ADR 0055)."""
        return self._search is not None and self._search.is_built()

    def wants_vector(self, text: str) -> bool:
        """Whether a ``find(text=…)`` needs ``text`` embedded (see :func:`search.wants_vector`)."""
        from a2kay.services.search import wants_vector  # noqa: PLC0415 — pulls the embedding stack; not every Retrieval wants it

        return self._search is not None and wants_vector(self._search, text, "hybrid")

    def search(
        self,
        query: str,
        limit: int = 8,
        *,
        kinds: Collection[str] | None = None,
        mode: SearchMode = "hybrid",
        query_vector: list[float] | None = None,
        visibility: Visibility,
    ) -> Results:
        """Name, text and related hits, one per entity, over an index :meth:`ensure_search` built.

        The build decision is ``IndexSet``'s, reached through :meth:`ensure_search`. It used
        to be the search verb's — a third place that knew how to build an index, beside
        ``reconcile`` and ``admin.reindex``. It is not repeated here: a build on the loop,
        outside the write guard, is the defect that method exists to remove. Only the
        search index is ensured there; re-deriving the graph from a read verb was a second
        O(vault) cost on every cold start.

        The name tier lives here because it reads the graph's ``node_key``; the search
        store holds only text.
        """
        return self._text.search(query, limit, kinds=kinds, mode=mode, query_vector=query_vector, visibility=visibility)

    def hits(self, found: Sequence[Hit], *, visibility: Visibility) -> list[SearchHit]:
        """Search hits on the spoke's wire: one per entity, named by ``ref`` with its title.

        A hit on markdown no kind places has no entity to name and is left out.
        """
        return self._text.hits(found, visibility=visibility)


def _edge_key(cursor: str | None) -> tuple[str, str] | None:
    """The ``(source_uri, key)`` an edges cursor resumes after; a cursor minted by
    another verb is a caller's mistake, refused as one."""
    decoded = cursor_codec.decode(cursor)
    if decoded is None:
        return None
    try:
        source_uri, key = json.loads(decoded)
    except (ValueError, TypeError) as exc:
        msg = "cursor is not a graph.edges cursor"
        raise InvalidArgumentError(msg, details={"argument": "cursor"}) from exc
    return str(source_uri), str(key)


#: The package's API, and the private names tests still import from here (they live in the submodules now).
