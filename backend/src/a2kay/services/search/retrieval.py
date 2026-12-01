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
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections import Counter, OrderedDict
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, cast

from async_scope import to_thread_joined
from lean_wire import is_empty
from page_tsv import Page
from partial_time import format_interval

from a2kay.core import cursor as cursor_codec
from a2kay.core.meta_schema import VIRTUAL_TIME_FIELD
from a2kay.core.sensitivity import PRIVATE, level_of, require_visible
from a2kay.core.typed_errors import IndexBuildingError, InvalidArgumentError, InvalidFilterError
from a2kay.core.uri import parse_anchor, resolution_key
from a2kay.services import addressing
from a2kay.services.addressing import ref_of
from a2kay.services.asks import ASK_KIND
from a2kay.services.graph.leg import GraphLeg
from a2kay.services.graph.leg import rank as graph_leg_rank
from a2kay.services.graph.store import CONTAINED_IN, MENTION, REFERENCES, ROOTS, FacetOn
from a2kay.services.links.resolution import mask_withheld_links
from a2kay.services.query_filter import (
    FILTER_COLUMNS,
    QueryShape,
    aspect_predicate,
    class_skipped_fields,
    compile_order,
    compile_where,
    echo_where,
    filtered_fields,
)
from a2kay.services.search.find_gate import FindGate
from a2kay.services.suggest import closest
from a2kay.wire.models import EdgeRow, EntityRow, Facets, FacetValue, FindPage, NameGuess, Neighbour, Passage, SearchHit

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Mapping, Sequence

    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.core.sensitivity import Visibility
    from a2kay.core.write_guard import WriteGuard
    from a2kay.services.graph.store import GraphReads, Node, Predicate, Sort
    from a2kay.services.indexes import IndexSet
    from a2kay.services.search.index import SearchStore
    from a2kay.services.search.query import Hit, Results, Tiers
    from a2kay.wire.models import SearchMatch, SearchMode

#: A person or an organization whose title or alias is the text is the answer to a name lookup: it ranks before
#: any other entity of that name (a2kay-ba8o.43). The bonus keeps the exact-over-prefix order of the name scores.
_PEOPLE_KINDS = frozenset({"person", "org"})
_PEOPLE_BONUS = 0.5

#: Kinds search never returns (an ask is a question waiting for the owner).
_UNSEARCHED = frozenset({ASK_KIND})
#: The most withheld private entities one find offers by name.
_NAMED_WITHHELD = 5
#: The columns a `find` was asked to put on each row (`fields=[…]`): each a prop or a link field.
Columns = tuple[FacetOn, ...]

#: Most values a facet counts (graph-index: "A query can count its rows by one field").
_FACET_VALUES = 20
#: More kinds than any ontology declares: counting entities by kind lists every kind.
_EVERY_KIND = 10_000
#: Most entities a related tier offers.
_RELATED_POOL = 50
#: How many questions' heads a service keeps for paging: a few agents each paging a handful of questions.
_HEADS_KEPT = 256
#: The `text` rows a question's own-order leg reads (qmd caps its every-word list alike).
_TEXT_LEG = 20
#: Longest passage text a row shows: the words around the match, not the section.
PASSAGE_CHARS = 120
#: A ``related`` row's passage: the chunk nearest the question, with no match to keep, so the cheaper window (a2kay-ztek).
_RELATED_PASSAGE_CHARS = 100
#: The rows of a page that name their linked entities: the top of the page, where an agent
#: reads on; further down, the links cost a quarter of the page and are one ``find`` away.
NEIGHBOUR_ROWS = 10
#: Edge types the engine names itself; every other is a field of a kind (ADR 0038).
_ENGINE_EDGES = frozenset({MENTION, CONTAINED_IN, REFERENCES})
_ENTITY_PREFIX = "kay://entity/"
#: Shortest text whose prefix is a name hit: two letters would name half the vault.
_PREFIX_MIN = 3


def ref_to_uri(ref: str | None) -> str | None:
    """Resolve a ``type/id`` entity ref to its canonical node URI, or ``None``.

    The id is canonicalized (padding-insensitive) so ``project/0136`` and ``project/136``
    both bind the same node. A ref lacking a ``type/id`` shape raises ``InvalidArgumentError`` from
    :func:`parse_anchor`, surfacing as an input error.
    """
    if ref is None:
        return None
    return str(parse_anchor(ref))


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
        #: The build running now, shared by whoever asks for the index meanwhile; and how far it is.
        self._build: asyncio.Task[None] | None = None
        self._progress: tuple[int, int] | None = None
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
        carried = _carried(after)
        return self._weak_heads.get(carried, frozenset()) if isinstance(carried, str) else frozenset()

    def _carried(self, after: tuple[object, str] | None) -> list[str] | None:
        """The head a question's cursor stands for: kept here, or carried whole by a cursor minted before tokens;
        ``None`` on the first page, or when the head left and the question ranks again."""
        carried = _carried(after)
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
        where: dict[str, str] | None = None,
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

        def plan() -> _Plan:
            types = None if is_empty(type_) else type_
            shape = QueryShape(schemas, types)
            # A field declared sensitive is no filter, order or count above the caller's level:
            # each would confirm or list its values (entity-sensitivity).
            for name in [*(_field_of(k) for k in where or {}), (order or "").removeprefix("-"), *(counts or ()), *(fields or ())]:
                if name:
                    require_visible(shape.level(name), name, visibility, member="field")
            kinds = _addressable(schemas)
            # A link field's value names an entity like an addressing argument does: a ref or a
            # name, refused when it names none — never a text compared with the file's spelling.
            matched = [self._linked(p, kinds, visibility) if p.kind == "link" else p for p in compile_where(shape, where)]
            predicates = [*matched, aspect_predicate(aspect, aspects, shape.type_)] if aspect is not None else matched
            sort = compile_order(shape, order)
            parent_uri = ROOTS if parent is not None and parent.strip() == ROOTS else self._existing(parent, kinds, "parent", visibility)
            backlinks_uri = self._existing(backlinks_of, kinds, "backlinks_of", visibility)
            outgoing_uri = self._existing(outgoing_of, kinds, "outgoing_of", visibility)
            edge_type = _edge(schemas, types, edge, linked=backlinks_uri is not None or outgoing_uri is not None)
            counts_on = _counts(shape, counts)
            columns = _columns(shape, fields)
            query_print = cursor_codec.fingerprint(
                [
                    text,
                    types,
                    parent_uri,
                    backlinks_uri,
                    outgoing_uri,
                    edge_type,
                    where or {},
                    aspect,
                    order,
                    list(counts or ()),
                    transitive,
                    list(phrasings),
                ]
            )
            after = self._cursors.resolve(cursor, query_print)
            scope = _Scope(
                type_=types,
                parent_uri=parent_uri,
                backlinks_of=backlinks_uri,
                outgoing_of=outgoing_uri,
                predicates=predicates,
                transitive=transitive,
                edge_type=edge_type,
                visibility=visibility,
            )
            return _Plan(
                types,
                shape,
                matched,
                predicates,
                sort,
                edge_type,
                counts_on,
                columns,
                query_print,
                after,
                scope,
                parent_uri,
                backlinks_uri,
                outgoing_uri,
            )

        has_text = text is not None and bool(text.strip())

        def finish(p: _Plan, found: FindPage) -> FindPage:
            undeclared = self._undeclared(p.shape, where, replace(p.scope, predicates=p.predicates[len(p.matched) :]))
            echo = None
            if found.total == 0:
                echo = {
                    "text": text.strip() if text is not None and text.strip() else None,
                    "type": p.types,
                    "parent": ref_of(p.parent_uri) if p.parent_uri is not None else None,
                    "backlinks_of": ref_of(p.backlinks_uri) if p.backlinks_uri is not None else None,
                    "outgoing_of": ref_of(p.outgoing_uri) if p.outgoing_uri is not None else None,
                    "edge": p.edge_type,
                    "where": echo_where(where, p.matched) or None,
                    "aspect": aspect,
                }
                echo = {k: v for k, v in echo.items() if v is not None}
            semantic = self._search.semantic() if has_text and self._search is not None else None
            warming = None
            if has_text:
                from a2kay.services.search import fuzzy  # noqa: PLC0415 — see `_exact`

                warming = "off" if fuzzy.SETTINGS.rerank is None else "warming" if fuzzy.rerank_warming() else None
            return found.model_copy(
                update={"undeclared": undeclared or None, "filter": echo or None, "semantic": semantic, "rerank": warming}
            )

        def first_hop() -> tuple[_Plan, FindPage | None, _Front | None]:
            """Everything up to the head, in one thread: the plan, then the list page or the exact tiers (a2kay-6x01.48)."""
            p = plan()
            if not has_text:
                listed = self._list_page(
                    p.scope,
                    sort=p.sort,
                    counts_on=p.counts_on,
                    columns=p.columns,
                    limit=limit,
                    after=p.after,
                    print_=p.query_print,
                    schemas=schemas,
                    compact=compact,
                )
                return p, finish(p, listed), None
            if order is not None:
                return p, None, None
            return p, None, self._front(text.strip() if text is not None else "", p.scope, p.counts_on, query_vector)

        # Every read of the graph and the index runs in a worker thread: the loop stays free to answer. A find is
        # a handful of hops (plan and exact tiers; the head; the rows), not one per query.
        p, done, front = await to_thread_joined(first_hop)
        if done is not None:
            return done
        assert text is not None  # noqa: S101 — a list page returned above
        if front is None:
            return await to_thread_joined(
                lambda: finish(
                    p,
                    self._ordered_text_page(
                        text.strip(),
                        p.scope,
                        sort=p.sort,
                        counts_on=p.counts_on,
                        columns=p.columns,
                        limit=limit,
                        after=p.after,
                        print_=p.query_print,
                        schemas=schemas,
                        vector=query_vector,
                        compact=compact,
                    ),
                )
            )
        return await self._text_page(
            text.strip(),
            p.scope,
            front,
            lambda found: finish(p, found),
            limit=limit,
            after=p.after,
            print_=p.query_print,
            schemas=schemas,
            columns=p.columns,
            vectors=[query_vector, *phrasing_vectors],
            phrasings=phrasings,
            compact=compact,
        )

    def _list_page(
        self,
        scope: _Scope,
        *,
        sort: Sort,
        counts_on: Sequence[FacetOn],
        columns: Columns,
        limit: int,
        after: tuple[object, str] | None,
        print_: str,
        schemas: Mapping[str, EntityType],
        compact: bool = False,
    ) -> FindPage:
        """``find`` without ``text``: the filtered entities in ``sort`` order, by keyset."""
        visibility = scope.visibility
        rows, total = self._graph.query_page(**scope.kwargs(), sort=sort, limit=limit + 1, after=_restore(after, sort))
        window = rows[:limit]
        next_cursor = None
        if len(rows) > limit and window:
            last, value = window[-1]
            next_cursor = self._cursors.mint(value.isoformat() if isinstance(value, datetime) else value, last.uri, print_)
        items = self._rows([n for n, _ in window], schemas, visibility, columns=columns, compact=compact)
        counts_page = self._counts(counts_on, scope)
        withheld = None
        if not visibility.admits("private"):
            withheld = len(self._graph.match_uris(**scope.counting(PRIVATE).kwargs())) - total or None
        return FindPage(items=items, next_cursor=next_cursor, total=total, counts=counts_page, withheld=withheld)

    def _undeclared(self, shape: QueryShape, where: Mapping[str, Any] | None, unfiltered: _Scope) -> dict[str, list[str]]:
        """Per field ``where`` needs held, the kinds in scope that do not declare it and have
        entities ``unfiltered`` (the query without its ``where``) admits: the kinds the filter
        left out whole, which an empty or short page would otherwise not say."""
        lacking = {name: kinds for name in filtered_fields(where) if (kinds := shape.lacking(name))}
        for name, kinds in class_skipped_fields(shape, where).items():
            lacking[name] = sorted({*lacking.get(name, []), *kinds})
        if not lacking:
            return {}
        held = {
            kind for kind, count in self._graph.facet(FacetOn("type", "column"), **unfiltered.kwargs(), limit=_EVERY_KIND) if kind and count
        }
        return {name: present for name, kinds in lacking.items() if (present := [k for k in kinds if k in held])}

    async def _text_page(
        self,
        text: str,
        scope: _Scope,
        front: _Front,
        finish: Callable[[FindPage], FindPage],
        *,
        columns: Columns,
        limit: int,
        after: tuple[object, str] | None,
        print_: str,
        schemas: Mapping[str, EntityType],
        vectors: Sequence[list[float] | None],
        phrasings: Sequence[str],
        compact: bool,
    ) -> FindPage:
        """``find(text=…)``: name, text and related rows, one per entity, over the filtered set.

        ``text`` alone decides the name and text tiers and the total; ``phrasings`` (the
        caller's other wordings of it) only widen the related tier. Every field of the page
        is read off one frozen :class:`_Ranked` (the exact tiers) and the :class:`_Window`
        cut from it: nothing is counted at one moment and listed at another.
        """
        from a2kay.services.search import stages  # noqa: PLC0415 — see `_exact`

        assert self._search is not None  # noqa: S101 — `_front` checked
        search = self._search
        vis = scope.visibility
        base, allowed, found, counts_page = front
        withheld = base.withheld if not vis.admits("private") else 0
        question = _fills(base, found) if after is None else _filled(after)
        # One word that matches nothing is a name that is not here: rows only close in meaning would read as answers (a2kay-ba8o.7).
        name_miss = found.lookup and not base.matches
        question = question and not name_miss
        multi_miss = not found.lookup and not found.exact_only and not base.matches and after is None
        related = 0
        weak = 0
        if question:
            # One ranking of text and related rows: ranked (and reranked) on the first page,
            # carried in the cursor after it, so a later page never reranks (a2kay-t053).
            carried = self._carried(after)
            if carried is None:
                head = await to_thread_joined(
                    lambda: self._head(text, phrasings, vectors, schemas, base=base, allowed=allowed, visibility=vis)
                )
            else:
                head = await to_thread_joined(
                    lambda: self._restore_head(carried, base, vectors[0], allowed, vis, weak=self._carried_weak(after))
                )
            if not base.matches:
                head = await to_thread_joined(lambda: _partial_first(self._partial(text, allowed, vis), head))
            if carried is None:
                head = _lead_with_a_match(head, base, limit)
            ranked = _blend(base, head)
            related = sum(1 for m in head if m.tier == "related")
            weak = sum(1 for m in head if m.weak)
            weak_refs = frozenset(ref_of(m.uri) for m in head if m.weak)
            token = self._remember([ref_of(m.uri) for m in head], weak_refs)
            win = _window(ranked, after=after, limit=limit, fills=True, head=token)
        else:
            win = _window(base, after=after, limit=limit, fills=False)

        def rows() -> FindPage:
            with stages.stage("enrich"):
                return enriched()

        def enriched() -> FindPage:
            nodes_by_uri = {n.uri: n for n in self._graph.nodes_at_uris([m.uri for m in win.matches], visibility=vis)}
            nodes = [nodes_by_uri[m.uri] for m in win.matches if m.uri in nodes_by_uri]
            shown = (
                _how_matched(win.matches)
                if compact
                else self._shown(search, nodes, {m.uri: m for m in win.matches}, found.patterns, vis, text=text, in_results=base.by_uri())
            )
            # A match deleted since the exact tiers were read is no row, and no match in the total either: the page
            # never counts more than it can show (a find is several hops, so a write can land between them).
            gone = sum(1 for m in win.matches if m.uri not in nodes_by_uri)
            guesses: list[NameGuess] = self._names_near(text, vis) if name_miss else []
            words: dict[str, int] = self._word_counts(text, allowed, vis) if multi_miss else {}
            rows = [
                *(_named_row(ref, title) for ref, title in base.named if after is None),
                *self._rows(nodes, schemas, vis, shown, columns=columns, compact=compact),
            ]
            blind = _blind_guesses(words, rows)
            return finish(
                FindPage(
                    items=[] if blind else rows,
                    next_cursor=None if blind or win.after is None else self._cursors.mint(*win.after, print_),
                    total=len(base.matches) + len(base.named) - gone,
                    related=None if blind else related or None,
                    weak=None if blind else weak or None,
                    counts=counts_page,
                    withheld=withheld or None,
                    withheld_kinds=dict(base.withheld_kinds) if withheld and base.withheld_kinds else None,
                    note=_miss_note(text, guesses, words, rows=bool(win.matches) and not blind) if name_miss or multi_miss else None,
                    did_you_mean=guesses or None,
                    words=words or None,
                )
            )

        return await to_thread_joined(rows)

    def _word_counts(self, text: str, allowed: set[str] | None, visibility: Visibility) -> dict[str, int]:
        """Per word of ``text`` that constrains a search, how many entities hold it (0: not known here)."""
        from a2kay.services.search.match import parse  # noqa: PLC0415 — see `_exact`

        assert self._search is not None  # noqa: S101 — `_text_page` checked
        out: dict[str, int] = {}
        for word in self._search.constraining(parse(text).words):
            found = self._search.matches([word], [], visibility=visibility)
            owners = self._owners([m.key for m in found], visibility)
            holders = {o[0] for o in owners.values() if allowed is None or o[0] in allowed}
            out[word] = len(holders)
        return out

    def _names_near(self, text: str, visibility: Visibility) -> list[NameGuess]:
        """The titles and aliases closest to ``text``, one per entity, best first (``services.suggest``)."""
        labels: dict[str, str] = {}
        for node in self._graph.all_nodes(visibility=visibility):
            if node.derived_from is not None or node.type in _UNSEARCHED:
                continue
            for i, name in enumerate(filter(None, (node.title or node.id, *node.aliases))):
                labels[f"{node.uri}\x00{i}"] = name
        out: dict[str, NameGuess] = {}
        for key, _score in closest(text, labels):
            uri = key.split("\x00", 1)[0]
            out.setdefault(uri, NameGuess(ref=ref_of(uri), name=labels[key]))
        return list(out.values())

    def _front(self, text: str, scope: _Scope, counts_on: Sequence[FacetOn], vector: list[float] | None) -> _Front:
        """The exact tiers of a text find and the counts over them: what its total is read off."""
        if self._search is None:
            msg = "search is not configured for this instance"
            raise RuntimeError(msg)
        ranked, allowed, tiers = self._exact(text, scope, vector)
        return ranked, allowed, tiers, self._counts(counts_on, scope.within(ranked.uris()))

    def _ordered_text_page(
        self,
        text: str,
        scope: _Scope,
        *,
        sort: Sort,
        counts_on: Sequence[FacetOn],
        columns: Columns,
        limit: int,
        after: tuple[object, str] | None,
        print_: str,
        schemas: Mapping[str, EntityType],
        vector: list[float] | None,
        compact: bool,
    ) -> FindPage:
        """``find(text=…, order=…)``: the exact rows sorted by a field, the structured keyset, over them only."""
        assert self._search is not None  # noqa: S101 — `_text_page` checked
        vis = scope.visibility
        base, _, found = self._exact(text, scope, vector)
        exact = scope.within(base.uris())
        counts_page = self._counts(counts_on, exact)
        withheld = base.withheld if not vis.admits("private") else 0
        rows, total = self._graph.query_page(**exact.kwargs(), sort=sort, limit=limit + 1, after=_restore(after, sort))
        window = rows[:limit]
        next_cursor = None
        if len(rows) > limit and window:
            last, value = window[-1]
            next_cursor = self._cursors.mint(value.isoformat() if isinstance(value, datetime) else value, last.uri, print_)
        nodes = [n for n, _ in window]
        evidence = (
            _how_matched(base.by_uri().values())
            if compact
            else self._shown(self._search, nodes, base.by_uri(), found.patterns, vis, text=text)
        )
        items = self._rows(nodes, schemas, vis, evidence, columns=columns, compact=compact)
        return FindPage(items=items, next_cursor=next_cursor, total=total, counts=counts_page, withheld=withheld or None)

    def _exact(self, text: str, scope: _Scope, vector: list[float] | None) -> tuple[_Ranked, set[str] | None, Tiers]:
        """The name and text tiers of ``text`` over ``scope``, ranked; the uris the filters
        admit; and the tiers as the search store found them.

        The exact tiers are uncapped, so below private they are matched up to private as
        well: the private matches are counted, never shown. Restricted is cut in SQL and
        never counted (entity-sensitivity D7). Every filter runs before any order or count.
        """
        from a2kay.services.search import query as tiered  # noqa: PLC0415 — pulls the search stack; not every Retrieval wants it

        assert self._search is not None  # noqa: S101 — `_text_page` checked
        vis = scope.visibility
        wide = vis if vis.admits("private") else PRIVATE
        allowed = self._graph.match_uris(**scope.counting(wide).kwargs()) if scope.narrows() else None
        found = tiered.tiers(self._search, text, visibility=wide)
        as_ref = resolution_key(text).lower()
        names = [
            (n, (3.0 if n.anchor.lower() == as_ref else 2.0) + (_PEOPLE_BONUS if n.type in _PEOPLE_KINDS else 0.0))
            for n in self._graph.nodes_named(text, visibility=wide)
            if n.derived_from is None and n.type not in _UNSEARCHED
        ]
        if len(text) >= _PREFIX_MIN:
            # A title or alias that starts with the text is a name too, after the exact ones.
            # Every one: the tier is counted, so no cap may cut it before the filters run.
            names += [(n, 1.0) for n in self._graph.nodes_prefixed(text, visibility=wide, limit=None) if n.type not in _UNSEARCHED]
        owners = self._owners([m.key for m in found.text], wide)
        withheld: set[str] = set()
        matches: dict[str, _Match] = {}
        for node, score in names:
            if allowed is not None and node.uri not in allowed:
                continue
            if not vis.admits(node.sensitivity_eff):
                withheld.add(node.uri)
            elif node.uri not in matches:
                matches[node.uri] = _Match(node.uri, "name", score, (node.title or node.id).casefold())
        ranked = []
        for m in found.text:
            owner = owners.get(m.key)
            if owner is None or (allowed is not None and owner[0] not in allowed):
                continue
            if not vis.admits(owner[1]):
                withheld.add(owner[0])
            else:
                ranked.append(m)
        for m in tiered.fuse_text(self._search, ranked, vector, visibility=vis):
            uri = owners[m.key][0]
            if uri not in matches:
                matches[uri] = _Match(uri, "text", m.score, "", m.top or (m.best_cid,), m.hits)
        # A private entity found by its name is offered by ref and title, so the agent links it instead of filing a twin
        # (a2kay-ba8o.44); restricted never reaches here (`wide` stops at private), and its text matches stay counted only.
        offered = {
            n.uri: (ref_of(n.uri), n.title or n.id)
            for n, _ in names
            if n.uri in withheld and n.uri not in matches and n.sensitivity_eff == PRIVATE.ceiling
        }
        hidden = withheld - set(matches) - set(offered)
        ranked_names = _Ranked.of(
            matches.values(),
            withheld=len(hidden),
            kinds=(ref_of(uri).split("/", 1)[0] for uri in hidden),
            named=list(offered.values())[:_NAMED_WITHHELD],
        )
        return ranked_names, allowed, found

    def _partial(self, text: str, allowed: set[str] | None, visibility: Visibility) -> tuple[_Match, ...]:
        """The entities holding most of a question's words, for when none holds them all:
        fewest missing first, each naming the words it lacks."""
        from a2kay.services.search import fuzzy  # noqa: PLC0415 — see `_exact`
        from a2kay.services.search.match import parse  # noqa: PLC0415 — see `_exact`

        assert self._search is not None  # noqa: S101 — `_text_page` checked
        parsed = parse(text)
        found = self._search.partial_matches(parsed.words, parsed.exact, visibility=visibility)
        owners = self._owners([m.key for m, _ in found], visibility)
        out: dict[str, _Match] = {}
        for m, missing in found:
            owner = owners.get(m.key)
            if owner is None or (allowed is not None and owner[0] not in allowed) or owner[0] in out:
                continue
            out[owner[0]] = _Match(owner[0], "partial", m.score, cids=m.top or (m.best_cid,), hits=m.hits, missing=missing)
            if len(out) >= fuzzy.SETTINGS.rerank_depth:
                break
        return tuple(out.values())

    def _head(
        self,
        text: str,
        phrasings: Sequence[str],
        vectors: Sequence[list[float] | None],
        schemas: Mapping[str, EntityType],
        *,
        base: _Ranked,
        allowed: set[str] | None,
        visibility: Visibility,
    ) -> tuple[_Match, ...]:
        """A question's head: the top entities after the name rows, `text` and `related`
        alike, best first — fused from the keyword, dense, every-word-in-one-chunk, text-tier
        and graph legs, then reranked; each over what ``visibility`` and the filters admit."""
        from a2kay.services.search import fuzzy, stages  # noqa: PLC0415 — see `_exact`

        assert self._search is not None  # noqa: S101 — `_text_page` checked
        store = self._search
        with stages.stage("graph"):
            leg = (
                graph_leg_rank(self._graph, text, schemas.keys(), unsearched=_UNSEARCHED, visibility=visibility)
                if fuzzy.SETTINGS.graph > 0
                else GraphLeg()
            )
        texts = [m for m in base.matches if m.tier == "text"]
        with stages.stage("fts"):
            every_word = [cid for cid, _ in store.lex_all(text, fuzzy.POOL, visibility=visibility, within=allowed)]
        own = [m.cids[0] for m in texts[:_TEXT_LEG] if m.cids]
        found = fuzzy.candidates(
            store,
            [text, *phrasings],
            vectors,
            graph=leg.ranked,
            extra=[(every_word, 2.0), (own, 1.0)],
            n=_RELATED_POOL + len(base.matches),
            visibility=visibility,
            within=allowed,
        )
        pool = fuzzy.rerank(store, text, found, leg.answers)
        owners = self._owners([r.key for r in pool], visibility)
        taken = base.by_uri()
        out: dict[str, _Match] = {}
        for r in pool:
            found_owner = owners.get(r.key)
            owner = found_owner[0] if found_owner is not None else None
            if owner is None or (allowed is not None and owner not in allowed) or owner in out:
                continue
            exact = taken.get(owner)
            if exact is not None and exact.tier == "name":
                continue
            # A related row the reranker rated under the floor stays and is flagged; a text match is never flagged (a2kay-ba8o.61).
            out[owner] = exact if exact is not None else _Match(owner, "related", cids=r.cids, weak=r.weak)
            if len(out) >= fuzzy.SETTINGS.rerank_depth:
                break
        return tuple(out.values())

    def _restore_head(
        self,
        refs: Sequence[str],
        base: _Ranked,
        vector: list[float] | None,
        allowed: set[str] | None,
        visibility: Visibility,
        *,
        weak: frozenset[str] = frozenset(),
    ) -> tuple[_Match, ...]:
        """The head a cursor carried, as the vault is now: a row the caller may no longer see
        or the filters no longer admit is gone; a `related` row shows its chunk nearest the text."""
        assert self._search is not None  # noqa: S101 — `_text_page` checked
        uris = [u for u in (ref_to_uri(r) for r in refs) if u is not None and (allowed is None or u in allowed)]
        visible = {n.uri for n in self._graph.nodes_at_uris(uris, visibility=visibility)}
        taken = base.by_uri()
        loose = [u for u in uris if u in visible and u not in taken]
        best = self._search.best_by_key(vector, loose, visibility=visibility)
        out: list[_Match] = []
        for uri in uris:
            exact = taken.get(uri)
            if exact is not None and exact.tier != "name":
                out.append(exact)
            elif exact is None and uri in visible:
                out.append(_Match(uri, "related", cids=(best[uri],) if uri in best else (), weak=ref_of(uri) in weak))
        return tuple(out)

    def _shown(
        self,
        store: SearchStore,
        nodes: Sequence[Node],
        evidence: Mapping[str, _Match],
        patterns: Sequence[str],
        visibility: Visibility,
        *,
        text: str,
        in_results: Collection[str] = (),
    ) -> dict[str, _Shown]:
        """What each row of a text query shows: how it matched (for a name reached through an
        alias, which alias: ``P168`` read as ``research/166`` looked like a miss), its passages
        (the section ``read`` opens, and the words there) and the other hits it is linked to. A linked
        entity the query did not find is not named: ``read`` and ``find(backlinks_of=…)`` list it (a2kay-6cwt.18)."""
        from a2kay.services.search import query as tiered  # noqa: PLC0415 — see `_exact`

        shown: dict[str, _Shown] = {}
        neighbours = self._neighbours([n.uri for n in nodes[:NEIGHBOUR_ROWS]], {*in_results, *evidence}, visibility)
        named = [n.uri for n in nodes if (ev := evidence.get(n.uri)) is not None and ev.tier == "name"]
        aliases = self._graph.aliases_matching(named, text)
        for node in nodes:
            ev = evidence.get(node.uri)
            if ev is None:
                continue
            passages: list[Passage] = []
            for cid in ev.cids:
                # A second passage only when it opens another section: two windows of one
                # section are one `read` away, and doubled the page (find-fuzzy-tier D7).
                found = tiered.passage(store, cid, patterns, width=_passage_width(ev.tier))
                if found is None or not found[1] or _restates(node.title, found[1]):
                    continue
                # A wikilink to a withheld entity shows its ref only, here as in a read (D9).
                text = mask_withheld_links(self._graph, node.derived_from or node.uri, found[1], visibility)
                if all((p.section, p.attachment) != (found[0], found[2]) and p.text != text for p in passages):
                    passages.append(Passage(section=found[0], text=text, attachment=found[2]))
            near = neighbours.get(node.uri, [])
            shown[node.uri] = _Shown(
                ev.tier,
                ev.hits,
                passages or None,
                near or None,
                aliases.get(node.uri),
                list(ev.missing) or None,
                weak=ev.weak or None,
            )
        return shown

    def _neighbours(self, uris: Sequence[str], in_results: set[str], visibility: Visibility) -> dict[str, list[Neighbour]]:
        """Up to :data:`_NEIGHBOURS` entities per uri that are linked to it and are hits of the query too.

        A neighbour the query did not find is left out: the agent that reads a hit gets every link in the read,
        and paying a title for it under each row repeated the same few entities across a page (a2kay-6cwt.18).
        Ranked: a child last (a container's own children crowded out the result it is confused with); then
        declared links and containment, then body mentions."""
        ends: dict[str, list[tuple[str, str, Literal["in", "out"]]]] = {}
        for uri in uris:
            pairs: list[tuple[str | None, str, Literal["in", "out"]]] = [
                *((e.target_uri, e.edge_type, "out") for e in self._graph.outgoing(uri)),
                *((e.source_uri, e.edge_type, "in") for e in self._graph.backlinks(uri)),
            ]
            ends[uri] = [(other, edge, way) for other, edge, way in pairs if other is not None and other != uri and other in in_results]
        # A withheld neighbour is not named at all: a row is no place for a stub.
        linked = list({o for pairs in ends.values() for o, _, _ in pairs})
        nodes = {n.uri: n for n in self._graph.nodes_at_uris(linked, visibility=visibility)}

        def rank(end: tuple[str, str, Literal["in", "out"]]) -> tuple[bool, bool]:
            _, edge, way = end
            return (edge == CONTAINED_IN and way == "in", edge in {MENTION, REFERENCES})

        out: dict[str, list[Neighbour]] = {}
        for uri, linked in ends.items():
            seen: dict[str, Neighbour] = {}
            ranked = sorted(linked, key=rank)
            for other, edge, way in ranked:
                node = nodes.get(other)
                if node is None or node.derived_from is not None or node.type in _UNSEARCHED or other in seen:
                    continue
                seen[other] = Neighbour(ref=ref_of(other), title=node.title, type=node.type, edge=edge, dir=way)
            out[uri] = list(seen.values())[:_NEIGHBOURS]
        return out

    def _owners(self, keys: Sequence[str], visibility: Visibility) -> dict[str, tuple[str, int]]:
        """Each search key's entity and its effective rank: itself, or the entity an inline
        item belongs to (which shares its level). A key that is no entity (a markdown file
        no kind places), or that ``visibility`` does not admit, has none."""
        uris = [k for k in keys if k.startswith(_ENTITY_PREFIX)]
        return {n.uri: (n.derived_from or n.uri, n.sensitivity_eff) for n in self._graph.nodes_at_uris(uris, visibility=visibility)}

    def _linked(self, predicate: Predicate, kinds: set[str], visibility: Visibility) -> Predicate:
        """A link field's predicate with its value resolved to the entity's uri."""
        target = self._existing(str(predicate.value), kinds, f"where.{predicate.field}", visibility)
        if target is None:
            msg = f"invalid_filter: {predicate.field} needs a ref or a name"
            raise InvalidFilterError(msg, hint="name the linked entity: `type/id` or its title", details={"field": predicate.field})
        return replace(predicate, value=target)

    def _existing(self, text: str | None, kinds: set[str], argument: str, visibility: Visibility) -> str | None:
        if is_empty(text) or text is None:
            return None
        found = addressing.resolve_existing(self._graph, text, kinds=kinds, argument=argument, visibility=visibility)
        node = self._graph.get_node(str(found))
        require_visible(node.sensitivity_eff if node is not None else 0, found.anchor, visibility)
        return str(found)

    def _rows(
        self,
        nodes: Sequence[Node],
        schemas: Mapping[str, EntityType],
        visibility: Visibility,
        shown: Mapping[str, _Shown] | None = None,
        *,
        columns: Columns = (),
        compact: bool = False,
    ) -> list[EntityRow]:
        if compact:
            return self._compact_rows(nodes, schemas, visibility, columns, shown)
        summaries = self._summaries(nodes, schemas, visibility)
        handles = self._handles(nodes, schemas)
        chosen = self._columns_of(nodes, columns)
        children = self._graph.child_counts([n.uri for n in nodes], visibility=visibility)
        out: list[EntityRow] = []
        for node in nodes:
            row = (shown or {}).get(node.uri, _NOT_SHOWN)
            out.append(
                EntityRow(
                    ref=ref_of(node.uri),
                    handle=handles.get(node.uri),
                    title=node.title,
                    sensitivity=level_of(node.sensitivity_eff),
                    when=_day_if_midnight(format_interval(node.when_lo, node.when_hi), node.when_source)
                    if node.when_lo and node.when_hi
                    else None,
                    when_source=_fallback_source(node, schemas),
                    derived_from=ref_of(node.derived_from) if node.derived_from else None,
                    summary=summaries.get(node.uri),
                    children=children.get(node.uri),
                    match=cast("SearchMatch | None", row.match),
                    hits=row.hits,
                    missing=row.missing,
                    weak=row.weak,
                    passages=row.passages,
                    related=row.related,
                    alias=row.alias,
                    fields=chosen.get(node.uri),
                )
            )
        return out

    def _compact_rows(
        self,
        nodes: Sequence[Node],
        schemas: Mapping[str, EntityType],
        visibility: Visibility,
        columns: Columns,
        matched: Mapping[str, _Shown] | None = None,
    ) -> list[EntityRow]:
        """``find(rows="compact")``: ref, title and status (and the columns asked for), one query for the page's statuses.

        A row of a text query also keeps its kind, how it matched and the words it lacks: without
        them the page cannot tell a name hit from a partial or related row (a2kay-6x01.32).

        A kind's ``status`` declared above what the call may see is left out, as a column of it would be refused."""
        visible = {
            kind
            for kind in {n.type for n in nodes}
            if kind in schemas and any(f.name == "status" and visibility.admits(f.sensitivity) for f in schemas[kind].fields)
        }
        shown = [n.uri for n in nodes if n.type in visible]
        held = self._graph.field_values(shown, ["status"], [])
        chosen = self._columns_of(nodes, columns)
        out: list[EntityRow] = []
        for node in nodes:
            row = (matched or {}).get(node.uri, _NOT_SHOWN)
            # A row of a text query keeps its kind: a ``type`` given is a ``type`` sent.
            kind = node.type if row.match is not None else ""
            out.append(
                EntityRow(
                    ref=ref_of(node.uri),
                    type=kind,
                    title=node.title,
                    sensitivity=level_of(node.sensitivity_eff),
                    status=next(iter(held.get(node.uri, {}).get("status", [])), None),
                    match=cast("SearchMatch | None", row.match),
                    missing=row.missing,
                    weak=row.weak,
                    fields=chosen.get(node.uri),
                )
            )
        return out

    def _handles(self, nodes: Sequence[Node], schemas: Mapping[str, EntityType]) -> dict[str, str]:
        """Each handled node's handle as people write it (``ADR 0007``), from the graph's property index."""
        wanted = [n.uri for n in nodes if n.type in schemas and schemas[n.type].handle is not None]
        if not wanted:
            return {}
        values = self._graph.field_values(wanted, ["handle"], [])
        by_uri = {n.uri: n for n in nodes}
        out: dict[str, str] = {}
        for uri, held in values.items():
            number = held.get("handle")
            label = schemas[by_uri[uri].type].handle_label(int(number[0])) if number and number[0].isdigit() else None
            if label:
                out[uri] = label
        return out

    def _columns_of(self, nodes: Sequence[Node], columns: Columns) -> dict[str, dict[str, str | list[str]]]:
        """Each node's values of the chosen ``columns``, one query for the page (links as refs)."""
        if not columns or not nodes:
            return {}
        held = self._graph.field_values(
            [n.uri for n in nodes], [c.field for c in columns if c.kind == "prop"], [c.field for c in columns if c.kind == "link"]
        )
        links = {c.field for c in columns if c.kind == "link"}
        out: dict[str, dict[str, str | list[str]]] = {}
        for uri, values in held.items():
            row: dict[str, str | list[str]] = {}
            for column in columns:
                shown = [ref_of(v) if column.field in links else v for v in values.get(column.field, []) if v]
                if shown:
                    row[column.field] = shown[0] if len(shown) == 1 else shown
            if row:
                out[uri] = row
        return out

    def _summaries(self, nodes: Sequence[Node], schemas: Mapping[str, EntityType], visibility: Visibility) -> dict[str, str]:
        """Each row's ``summary`` from the index: ``field=value`` joined by `` · `` (D14); a
        field declared above ``visibility`` is left out, and so is one at its kind's default
        (a2kay-rded): the default says nothing the kind's ``intro`` does not."""
        wanted = {n.uri: _visible_summary(schemas[n.type], visibility) for n in nodes if n.type in schemas and schemas[n.type].summary}
        if not wanted:
            return {}
        props: set[str] = set()
        links: set[str] = set()
        for schema in wanted.values():
            specs = {f.name: f for f in schema.fields}
            for name in schema.summary:
                spec = specs.get(name)
                (links if spec is not None and spec.link_target is not None else props).add(name)
        values = self._graph.field_values(list(wanted), sorted(props), sorted(links))
        out: dict[str, str] = {}
        when_of = {n.uri: n.when_source for n in nodes}
        for uri, schema in wanted.items():
            held = values.get(uri, {})
            specs = {f.name: f for f in schema.fields}
            parts = []
            for name in schema.summary:
                shown = [ref_of(v) for v in held.get(name, []) if v]
                if name == when_of[uri]:
                    continue  # the row's `when` says it (a2kay-6cwt readability run 2)
                if shown and not _at_default(specs.get(name), shown):
                    parts.append(f"{name}={', '.join(shown)}")
            if parts:
                out[uri] = " · ".join(parts)
        return out

    def _counts(self, counts_on: Sequence[FacetOn], scope: _Scope) -> list[Facets] | None:
        """One breakdown per field of ``counts_on`` over ``scope``, or None when none was asked."""
        return [self._facets(on, scope) for on in counts_on] or None

    def _facets(self, facet_on: FacetOn, scope: _Scope) -> Facets:
        """The counts by ``facet_on`` over ``scope``: one more value is asked for than is
        shown, so a cut list says so (``truncated``)."""
        counted = self._graph.facet(facet_on, **scope.kwargs(), limit=_FACET_VALUES + 1)
        # A link value is a ref; its title saves the caller one read per value.
        linked = [v for v, _ in counted[:_FACET_VALUES] if v is not None and v.startswith(_ENTITY_PREFIX)]
        titles = {n.uri: n.title for n in self._graph.nodes_at_uris(linked, visibility=scope.visibility)} if linked else {}
        values = [
            FacetValue(value=ref_of(v) if v is not None else None, count=c, title=titles.get(v) if v is not None else None)
            for v, c in counted[:_FACET_VALUES]
        ]
        return Facets(field=facet_on.field, values=values, truncated=True if len(counted) > _FACET_VALUES else None)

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

    def broken_refs(self, *, visibility: Visibility) -> list[dict[str, Any]]:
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
    def suggest(link_text: str, choices: dict[str, str]) -> list[dict[str, Any]]:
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
        if not cold or self._begin_build(guard) is None:
            return wants
        done, total = self._progress or (0, 0)
        details: dict[str, Any] = {"stage": "indexing"}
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
        return self._begin_build(guard)

    def _begin_build(self, guard: WriteGuard) -> asyncio.Task[None] | None:
        """The running build, or a new one (on the loop); ``None`` when the index cannot be built here."""
        if self._search is None or self._indexes is None:
            return None
        if self._build is None or self._build.done():
            self._build = asyncio.ensure_future(self._build_search(guard))
            self._build.add_done_callback(self._built)
        return self._build

    async def _build_search(self, guard: WriteGuard) -> None:
        assert self._search is not None  # noqa: S101 — `_start_build` checked
        assert self._indexes is not None  # noqa: S101 — `_start_build` checked
        previous = self._search.progress

        def note(done: int, total: int) -> None:
            self._progress = (done, total)
            if previous is not None:
                previous(done, total)

        self._search.progress = note
        try:
            async with guard:
                await to_thread_joined(self._indexes.ensure)
        finally:
            self._search.progress = previous
            self._progress = None

    async def settle(self) -> None:
        """The running build, stopped before the stores close (a2kay-6x01.38): cancelled while it waits for the
        write guard, waited for once its thread runs. Python cannot stop a thread, and closing the store under
        one crashes the process. A refused ``find`` and serve's warm stage leave a build no one else awaits."""
        if self._build is not None and not self._build.done():
            _ = self._build.cancel()
            _ = await asyncio.wait([self._build])

    @staticmethod
    def _built(task: asyncio.Task[None]) -> None:
        """A build nobody awaits (a refused ``find`` began it) must not fail unseen; the next ask starts another."""
        if not task.cancelled() and (exc := task.exception()) is not None:
            logging.getLogger(__name__).error("building the search index failed", exc_info=exc)

    def text_ready(self) -> bool:
        """Whether :meth:`search` can be asked now without building anything: a configured, built index.
        A write cannot build one (it holds the write scope), so it asks this first (ADR 0055)."""
        return self._search is not None and self._search.is_built()

    def wants_vector(self, text: str) -> bool:
        """Whether a ``find(text=…)`` needs ``text`` embedded (see :func:`search.wants_vector`)."""
        from a2kay.services.search import wants_vector  # noqa: PLC0415 — see `search`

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
        from a2kay.services.search import search as run_search  # noqa: PLC0415 — pulls the embedding stack; not every Retrieval wants it

        if self._search is None:
            msg = "search is not configured for this instance"
            raise RuntimeError(msg)
        named = self._named(query, kinds, visibility) if mode == "hybrid" else []
        return run_search(
            self._search,
            query,
            limit,
            kinds=kinds,
            mode=mode,
            named=named,
            query_vector=query_vector,
            # The keys :meth:`hits` can name: an entity the caller sees, never a loose file.
            entities=lambda keys: self._owners(keys, visibility).keys(),
            visibility=visibility,
        )

    def hits(self, found: Sequence[Hit], *, visibility: Visibility) -> list[SearchHit]:
        """Search hits on the spoke's wire: one per entity, named by ``ref`` with its title.

        A hit on markdown no kind places has no entity to name and is left out.
        """
        nodes = {n.uri: n for n in self._graph.nodes_at_uris([h.node_uri for h in found if h.node_uri], visibility=visibility)}
        return [
            SearchHit(
                ref=ref_of(h.node_uri),
                type=h.type or nodes[h.node_uri].type,
                title=nodes[h.node_uri].title,
                snippet=h.snippet,
                score=h.score,
                match=h.match,
                hits=h.hits,
            )
            for h in found
            if h.node_uri is not None and h.node_uri in nodes
        ]

    def _named(self, query: str, kinds: Collection[str] | None, visibility: Visibility) -> list[Hit]:
        from a2kay.services.search.query import Hit  # noqa: PLC0415 — see `search`

        nodes = self._graph.nodes_named(query.strip(), visibility=visibility)
        return [
            Hit(node_uri=n.uri, type=n.type, file=n.path or "", line=1, snippet=n.title or n.id, score=1.0, match="name")
            for n in nodes
            if n.path and n.type not in _UNSEARCHED and (not kinds or n.type in kinds)
        ]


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


def _restore(after: tuple[object, str] | None, sort: Sort) -> tuple[object, str] | None:
    """A cursor's sort value back in the type the column holds; JSON carried it as text."""
    if after is None:
        return None
    value, uri = after
    if value is None:
        return None, uri
    try:
        if sort.kind in {"time", "when"}:
            return datetime.fromisoformat(str(value)), uri
        if sort.kind == "num":
            return float(str(value)), uri
    except ValueError as exc:
        msg = "malformed cursor"
        raise InvalidArgumentError(msg, details={"argument": "cursor"}) from exc
    return str(value), uri


Tier = Literal["name", "text", "partial", "related"]
_TIER_RANK: dict[str, int] = {"name": 0, "text": 1, "partial": 2, "related": 3}


@dataclass(frozen=True)
class _Match:
    """How a text query reached one entity: its tier, its score in that tier (higher first),
    a name's folded title (names of one score read alphabetically), its best chunks (best
    first), and how many of its chunks matched (the text tier only)."""

    uri: str
    tier: Tier
    score: float = 0.0
    label: str = ""
    cids: tuple[int, ...] = ()
    hits: int | None = None
    #: Where a question placed it: 0 names, 1 the head, 2 the text rows after it. A lookup
    #: sorts by tier.
    band: int | None = None
    #: The words of the text a ``partial`` match lacks.
    missing: tuple[str, ...] = ()
    #: A ``related`` row the reranker rated under ``Settings.related_floor``: kept, and flagged.
    weak: bool = False

    @property
    def rank(self) -> int:
        return _TIER_RANK[self.tier] if self.band is None else self.band

    @property
    def key(self) -> tuple[int, float, str, str]:
        """Where it sorts, and what a cursor resumes after: ``(rank, -score, label, uri)``."""
        return (self.rank, -self.score, self.label, self.uri)


@dataclass(frozen=True)
class _Ranked:
    """The exact tiers of one text query, ranked: one match per entity, filtered and admitted
    only. ``withheld`` counts the private matches the caller is not shown (D7, D8). Every
    field of a page is derived from this one value."""

    matches: tuple[_Match, ...]
    withheld: int = 0
    withheld_kinds: tuple[tuple[str, int], ...] = ()
    #: The private entities whose name matched and the call was not shown, as ``(ref, title)``: offered by name only (ADR 0077).
    named: tuple[tuple[str, str], ...] = ()

    @classmethod
    def of(cls, matches: Iterable[_Match], *, withheld: int, kinds: Iterable[str] = (), named: Iterable[tuple[str, str]] = ()) -> _Ranked:
        counted = sorted(Counter(kinds).items())
        return cls(tuple(sorted(matches, key=lambda m: m.key)), withheld, tuple(counted), tuple(named))

    def uris(self) -> list[str]:
        return [m.uri for m in self.matches]

    def by_uri(self) -> dict[str, _Match]:
        return {m.uri: m for m in self.matches}


@dataclass(frozen=True)
class _Window:
    """One page cut from a :class:`_Ranked`: its matches and the cursor to the next."""

    matches: tuple[_Match, ...]
    #: The ``(sort value, uri)`` of the page's last row when more follow: what the next cursor stands for.
    after: tuple[object, str] | None


def _window(ranked: _Ranked, *, after: tuple[object, str] | None, limit: int, fills: bool, head: str = "") -> _Window:
    """The page of ``ranked`` after the cursor's row, by keyset on :attr:`_Match.key`.

    The anchor is looked up in the ranking as it is now, so a write that moves every score
    (BM25 and RRF are relative) does not move the page; when the anchor left its band, the
    page resumes after the key the cursor carried. A row written before the anchor is not
    shown on a later page; none is shown twice. The cursor carries ``fills`` (whether the
    query is a question, decided on the first page) and a question's ``head``.
    """
    start = 0
    if after is not None:
        rank_, score, label, anchor = _resume(after)
        now = next((i for i, m in enumerate(ranked.matches) if m.uri == anchor), None)
        if now is not None and ranked.matches[now].rank == rank_:
            start = now + 1
        else:
            start = next((i for i, m in enumerate(ranked.matches) if m.key > (rank_, -score, label, anchor)), len(ranked.matches))
    rest = ranked.matches[start:]
    page = rest[:limit]
    if len(rest) > limit and page:
        last = page[-1]
        value: list[object] = [last.rank, last.score, last.label, fills]
        if fills:
            value.append(head)
        return _Window(page, (value, last.uri))
    return _Window(page, None)


def _blend(base: _Ranked, head: Sequence[_Match]) -> _Ranked:
    """A question's ranking: the name rows, the head in its order, then the text rows it left out."""
    shown = {m.uri for m in head}
    names = [m for m in base.matches if m.tier == "name"]
    ranked = [replace(m, band=1, score=float(len(head) - i)) for i, m in enumerate(head)]
    after = [replace(m, band=2) for m in base.matches if m.tier == "text" and m.uri not in shown]
    return _Ranked.of([*names, *ranked, *after], withheld=base.withheld, named=base.named)


def _lead_with_a_match(head: tuple[_Match, ...], base: _Ranked, limit: int) -> tuple[_Match, ...]:
    """``head`` with its best counted row (a text or partial match) in the last slot of the first page, when that page has none.

    ``total`` counts those rows, and the ranking mixes them with related rows on purpose (find-ranking-redesign §4.4), so a
    page of a few rows can hold only related ones beside "total: 1" and read as a miss (a2kay-e20a). Nothing else moves; a
    name row on the page, or a page of one row, leaves the head as it is."""
    if limit < 2 or any(m.tier == "name" for m in base.matches) or any(m.tier != "related" for m in head[:limit]):
        return head
    taken = {m.uri for m in head}
    best = next((m for m in head[limit:] if m.tier != "related"), None) or next(
        (m for m in base.matches if m.tier == "text" and m.uri not in taken), None
    )
    if best is None:
        return head
    rest = [m for m in head if m.uri != best.uri]
    return (*rest[: limit - 1], best, *rest[limit - 1 :])


def _named_row(ref: str, title: str) -> EntityRow:
    """A private match the call was not shown, as a row: its ref and title (so the agent links it), marked withheld, nothing else."""
    return EntityRow(ref=ref, title=title, sensitivity="private", withheld=True, match="name")


_LIST_MARK = re.compile(r"^\s*(?:[-*+]\s+)?(?:\[[ xX]\]\s+)?#*\s*")


def _passage_width(tier: str) -> int:
    return _RELATED_PASSAGE_CHARS if tier == "related" else PASSAGE_CHARS


def _restates(title: str | None, passage: str) -> bool:
    """Whether ``passage`` says nothing the title does not: its words, once a list marker, an ellipsis, case and spacing are
    set aside, are a run of the title's. A passage is a window that starts a quarter of its width before the hit, so it may
    begin or end inside a word (``er gloves``): the cut first or last word is set aside too, when that leaves most of the
    passage. A hit in the title adds no passage (a2kay-6cwt readability run 3)."""
    if not title:
        return False
    flat = [" ".join(_LIST_MARK.sub("", s).replace("…", " ").replace("...", " ").casefold().split()) for s in (title, passage)]
    whole, text = flat
    words = text.split()
    windows = [text, " ".join(words[1:]), " ".join(words[:-1]), " ".join(words[1:-1])]
    return any(w and w in whole and len(w) * 5 >= len(text) * 4 for w in windows)


def _day_if_midnight(when: str, source: str | None) -> str:
    """``when`` as its date when it is a ``created`` instant at 00:00:00Z: no time of day was recorded, so 10 B say all it knows."""
    return when.removesuffix("T00:00:00Z") if source == "created" else when


def _blind_guesses(words: Mapping[str, int], rows: Sequence[EntityRow]) -> bool:
    """Whether a miss's rows are only weak guesses at words the vault never holds: every word counts none, and the reranker
    rated every row under its floor. The note and ``words`` already say nothing matched, so the rows are noise (a2kay-6cwt)."""
    return bool(words) and not any(words.values()) and bool(rows) and all(r.weak for r in rows)


def _miss_note(text: str, guesses: Sequence[NameGuess], words: Mapping[str, int], *, rows: bool) -> str:
    """What a text that matched nothing tells the agent: that nothing matches, which words the vault
    does not know, what to do, and that any related row is close in meaning only."""
    if not words:
        return f"no entity matches {text!r}" + ("; the closest names are in did_you_mean" if guesses else "")
    unknown = [w for w, n in words.items() if n == 0]
    why = (
        f"{', '.join(map(repr, unknown))} match{'es' if len(unknown) == 1 else ''} no item"
        if unknown
        else "each word is in some item but no item holds them all"
    )
    if unknown and len(unknown) == len(words):
        todo = "check the spelling, search by name"
    else:
        todo = ("drop that word" if len(unknown) == 1 else "drop those words") if unknown else "search fewer words"
        todo += ", search by name" if unknown else ", by name"
    todo += ", or filter with type or where"
    tail = "; rows marked related are close in meaning only, not matches" if rows else ""
    return f"no entity matches {text!r}: {why}; to look further {todo}{tail}"


def _partial_first(partial: Sequence[_Match], head: Sequence[_Match]) -> tuple[_Match, ...]:
    """A question's head when no entity holds every word: the entities holding most of them
    first, then the head's rows only close in meaning; no longer than the head may be."""
    from a2kay.services.search import fuzzy  # noqa: PLC0415 — see `_exact`

    taken = {m.uri for m in partial}
    return (*partial, *(m for m in head if m.uri not in taken))[: max(fuzzy.SETTINGS.rerank_depth, len(head))]


def _fills(base: _Ranked, found: Tiers) -> bool:
    """Whether a text is a question (one ranking of text and related rows) rather than a
    lookup: never an exact-term text, and a one-word text only when it has no match.
    Decided from the exact tiers alone — never from ``limit`` or the page — so every page of
    a query agrees."""
    from a2kay.services.search import fuzzy  # noqa: PLC0415 — see `_exact`

    return not found.exact_only and (not base.matches or (fuzzy.SETTINGS.fill and not found.lookup))


def _resume(after: tuple[object, str]) -> tuple[int, float, str, str]:
    """A text cursor's ``(rank, score, label, uri)``; anything else is a malformed cursor."""
    value, uri = after
    msg = "malformed cursor"
    try:
        tier, score, label, _, *_ = cast("list[object]", value)
    except (TypeError, ValueError) as exc:
        raise InvalidArgumentError(msg, details={"argument": "cursor"}) from exc
    if not isinstance(tier, int) or not isinstance(score, int | float) or not isinstance(label, str):
        raise InvalidArgumentError(msg, details={"argument": "cursor"})
    return tier, float(score), label, uri


def _filled(after: tuple[object, str]) -> bool:
    """The question-or-lookup decision a text cursor carries from the first page."""
    _resume(after)
    return bool(cast("list[object]", after[0])[3])


def _carried(after: tuple[object, str] | None) -> list[str] | str | None:
    """The head a question's cursor stands for, as its token (or whole, in a cursor minted before tokens), or ``None`` on the first page."""
    if after is None:
        return None
    value = cast("list[object]", after[0])
    head = value[4] if len(value) > 4 else None  # the fifth slot of a text cursor
    if isinstance(head, str):
        return head
    if not isinstance(head, list) or not all(isinstance(r, str) for r in cast("list[object]", head)):
        msg = "malformed cursor"
        raise InvalidArgumentError(msg, details={"argument": "cursor"})
    return cast("list[str]", head)


@dataclass(frozen=True)
class _Shown:
    """What a text query's row carries beside the entity itself."""

    match: str | None = None
    hits: int | None = None
    passages: list[Passage] | None = None
    related: list[Neighbour] | None = None
    alias: str | None = None
    missing: list[str] | None = None
    weak: bool | None = None


_NOT_SHOWN = _Shown()


def _how_matched(matches: Iterable[_Match]) -> dict[str, _Shown]:
    """What a compact row of a text query keeps: how it matched, and the words a partial row lacks."""
    return {m.uri: _Shown(m.tier, missing=list(m.missing) or None, weak=m.weak or None) for m in matches}


#: Most linked entities a row names.
_NEIGHBOURS = 3


@dataclass(frozen=True)
class _Scope:
    """The structural half of a ``find``: what narrows the entities before any text ranks them."""

    type_: str | list[str] | None
    parent_uri: str | None
    backlinks_of: str | None
    outgoing_of: str | None
    predicates: Sequence[Predicate]
    transitive: bool
    edge_type: str | None
    visibility: Visibility
    within_uris: tuple[str, ...] | None = None

    def kwargs(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "type_": self.type_,
            "parent_uri": self.parent_uri,
            "backlinks_of": self.backlinks_of,
            "outgoing_of": self.outgoing_of,
            "predicates": self.predicates,
            "transitive": self.transitive,
            "edge_type": self.edge_type,
            "visibility": self.visibility,
        }
        if self.within_uris is not None:
            out["within"] = list(self.within_uris)
        return out

    def narrows(self) -> bool:
        return any(v is not None for v in (self.type_, self.parent_uri, self.backlinks_of, self.outgoing_of)) or bool(self.predicates)

    def within(self, uris: Sequence[str]) -> _Scope:
        return replace(self, within_uris=tuple(uris))

    def counting(self, visibility: Visibility) -> _Scope:
        """The same filter under ``visibility``: what is matched before the withheld are cut."""
        return replace(self, visibility=visibility)


_Front = tuple["_Ranked", "set[str] | None", "Tiers", "list[Facets] | None"]


class _Plan(NamedTuple):
    """What ``page`` works out from its arguments and the graph before it reads a page: refs resolved, filters compiled."""

    types: str | list[str] | None
    shape: QueryShape
    matched: list[Predicate]
    predicates: list[Predicate]
    sort: Sort
    edge_type: str | None
    counts_on: list[FacetOn]
    columns: Columns
    query_print: str
    after: tuple[object, str] | None
    scope: _Scope
    parent_uri: str | None
    backlinks_uri: str | None
    outgoing_uri: str | None


def _field_of(key: str) -> str:
    """A ``where`` key's field name, before any operator suffix (``date>=`` → ``date``)."""
    for op in (">=", "<=", "!=", ">", "<"):
        if key.endswith(op):
            return key.removesuffix(op)
    return key


def _fallback_source(node: Node, schemas: Mapping[str, EntityType]) -> str | None:
    """``created`` when the kind declares a time field and the entity's was empty. A kind with no
    time field has ``created`` for its time: that is no fallback, and the row does not say so."""
    schema = schemas.get(node.type)
    return "created" if node.when_source == "created" and schema is not None and schema.time_fields else None


def _at_default(spec: FieldSpec | None, shown: Sequence[str]) -> bool:
    """Whether the one value ``shown`` is the default of the field ``spec`` declares."""
    default = None if spec is None else spec.default
    return default is not None and len(shown) == 1 and shown[0].lower() == str(default).lower()


def _visible_summary(schema: EntityType, visibility: Visibility) -> EntityType:
    """``schema`` with its summary cut to the fields ``visibility`` admits."""
    hidden = {f.name for f in schema.fields if f.sensitivity is not None and not visibility.admits(f.sensitivity)}
    return schema.model_copy(update={"summary": tuple(n for n in schema.summary if n not in hidden)}) if hidden else schema


def _addressable(schemas: Mapping[str, EntityType]) -> set[str]:
    """The kinds a ``type/id`` may name: every file kind and every inline kind."""
    inline = {f.node_kind for s in schemas.values() for f in s.fields if f.node_kind is not None}
    return {*schemas, *inline}


def _edge(schemas: Mapping[str, EntityType], types: str | list[str] | None, edge: str | None, *, linked: bool) -> str | None:
    """``edge`` checked: it narrows a link walk, and names an edge the kinds in scope know."""
    if is_empty(edge) or edge is None:
        return None
    if not linked:
        msg = "invalid_argument: edge narrows backlinks_of or outgoing_of; pass one of them"
        raise InvalidArgumentError(msg, details={"argument": "edge", "value": edge})
    names = [types] if isinstance(types, str) else types
    kinds = [schemas[n] for n in names if n in schemas] if names else list(schemas.values())
    known = {f.name for s in kinds for f in s.fields if f.link_target is not None or f.node_kind is not None}
    allowed = sorted(known | _ENGINE_EDGES)
    if edge in allowed:
        return edge
    reason = f"{edge!r} is no edge of {', '.join(names or ['any kind'])}"
    finding = {"check": "undeclared_edge", "field": "edge", "reason": reason}
    msg = f"edge: {reason}"
    raise InvalidFilterError(
        msg,
        hint="pick an edge from `details.findings[].allowed`",
        details={"type": ", ".join(names) if names else None, "findings": [{**finding, "value": edge, "allowed": allowed}]},
    )


def _columns(shape: QueryShape, fields: Sequence[str] | None) -> Columns:
    """What ``fields`` asks each row to carry, or ``invalid_argument`` naming the fields it may."""
    if fields is None or is_empty(list(fields)):
        return ()
    chosen: list[FacetOn] = []
    for name in fields:
        field = shape.field(name)
        if field is None or shape.opaque(name) or field.kind in {"column", "when"}:
            allowed = sorted(
                n
                for n in shape.names()
                if n != VIRTUAL_TIME_FIELD
                and not shape.opaque(n)
                and (f := shape.field(n)) is not None
                and f.kind not in {"column", "when"}
            )
            msg = f"invalid_argument: {name!r} is not a field a row can carry"
            details = {"argument": "fields", "value": name, "allowed": allowed}
            raise InvalidArgumentError(msg, hint="name fields from `details.allowed`", details=details)
        chosen.append(FacetOn(name, "link" if field.is_link else "prop"))
    return tuple(dict.fromkeys(chosen))


def _counts(shape: QueryShape, counts: Sequence[str] | None) -> list[FacetOn]:
    """What ``counts`` counts by, field by field, or ``invalid_argument`` naming the fields it may."""
    if counts is None or is_empty(list(counts)):
        return []
    chosen: list[FacetOn] = []
    for name in dict.fromkeys(counts):
        if name == "type" or name in FILTER_COLUMNS:
            chosen.append(FacetOn(name, "column"))
            continue
        field = shape.field(name)
        if field is not None and name != VIRTUAL_TIME_FIELD and not shape.opaque(name) and field.kind not in {"column", "when"}:
            chosen.append(FacetOn(name, "link" if field.is_link else "prop"))
            continue
        allowed = sorted({n for n in shape.names() if n != VIRTUAL_TIME_FIELD} | {"type"})
        msg = f"invalid_argument: cannot count by {name!r}"
        details = {"argument": "counts", "value": name, "allowed": allowed}
        raise InvalidArgumentError(msg, hint="count by fields from `details.allowed`", details=details)
    return chosen


__all__ = ["Retrieval", "ref_to_uri"]
