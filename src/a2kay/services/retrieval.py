"""``Retrieval`` — the metadata read path, which never opens a file.

The other half of the split :class:`~a2kay.services.entity_store.EntityStore` makes. The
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

import json
from datetime import datetime
from typing import TYPE_CHECKING, Any

from page_tsv import Page
from rapidfuzz import fuzz, process

from a2kay.core import cursor as cursor_codec
from a2kay.core.off_loop import to_thread_joined
from a2kay.core.time_interval import format_interval
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import parse_anchor
from a2kay.services.asks import ASK_KIND
from a2kay.services.query_filter import QueryShape, compile_order, compile_where
from a2kay.wire.models import EdgeRow, EntitySummary, QueryPage

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping

    from a2kay.core.schema import EntityType
    from a2kay.core.write_guard import WriteGuard
    from a2kay.services.graph_store import GraphReads, Node, Sort
    from a2kay.services.indexes import IndexSet
    from a2kay.services.search.index import SearchStore
    from a2kay.services.search.query import Hit, Results
    from a2kay.wire.models import SearchMode

_SUGGEST_LIMIT = 3
#: Kinds search never returns (an ask is a question waiting for the owner).
_UNSEARCHED = frozenset({ASK_KIND})
_SUGGEST_CUTOFF = 60.0  # 0..100 RapidFuzz score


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
    the store through :class:`~a2kay.services.graph_store.GraphReads` directly; routing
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

    # --- paged node queries -----------------------------------------------

    def page(
        self,
        *,
        schemas: Mapping[str, EntityType],
        type_: str | None = None,
        parent: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        where: dict[str, str] | None = None,
        order: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
        transitive: bool = True,
    ) -> QueryPage:
        """One ordered page of nodes, keyset-paginated, with the total match count.

        ``type``, every ``where`` key and value and ``order`` are checked against
        ``schemas`` first (04-loud-closed-world) and typed by it (02-time-and-order).
        Cursor encoding lives here rather than at the verb: the cursor IS the ordering
        key of the query underneath, and it is bound to the query that minted it.
        """
        shape = QueryShape(schemas, type_)
        predicates = compile_where(shape, where)
        sort = compile_order(shape, order)
        query_print = cursor_codec.fingerprint([type_, parent, backlinks_of, outgoing_of, where or {}, order, transitive])
        after = cursor_codec.decode_bound(cursor, query_print)
        # One extra row decides whether a next page exists.
        rows, total = self._graph.query_page(
            type_=type_,
            parent_uri=ref_to_uri(parent),
            backlinks_of=ref_to_uri(backlinks_of),
            outgoing_of=ref_to_uri(outgoing_of),
            predicates=predicates,
            sort=sort,
            transitive=transitive,
            limit=limit + 1,
            after=_restore(after, sort),
        )
        window = rows[:limit]
        next_cursor = None
        if len(rows) > limit and window:
            last, value = window[-1]
            next_cursor = cursor_codec.encode_bound(value.isoformat() if isinstance(value, datetime) else value, last.uri, query_print)
        return QueryPage(items=[_summary(n) for n, _ in window], next_cursor=next_cursor, total=total)

    def edges(self, *, edge_type: str, source_type: str | None = None, limit: int = 500, cursor: str | None = None) -> Page[EdgeRow]:
        """One page of edges of ``edge_type`` — the set read a job makes instead of one
        ``backlinks`` call per node. The cursor is the last edge's ``(source_uri, key)``."""
        edges = self._graph.edges_of_type(edge_type, source_type=source_type, limit=limit + 1, after=_edge_key(cursor))
        window = edges[:limit]
        next_cursor = cursor_codec.encode(json.dumps([window[-1].source_uri, window[-1].key])) if len(edges) > limit and window else None
        items = [
            EdgeRow(source_uri=e.source_uri, edge_type=e.edge_type, target_uri=e.target_uri, text=e.text, origin=e.origin) for e in window
        ]
        return Page(items=items, next_cursor=next_cursor)

    # --- diagnosis ---------------------------------------------------------

    def broken_refs(self) -> list[dict[str, Any]]:
        """Unresolved links, each with up to three fuzzy suggestions.

        The only place fuzzy matching lives — the resolver layer stays exact-id per
        ADR 0006 and ADR 0030, so a suggestion is something a human reads, never
        something a2kay binds on.
        """
        choices = {n.uri: (n.title or n.id) for n in self._graph.all_nodes()}
        return [
            {
                "source_uri": edge.source_uri,
                "link_text": edge.text,
                "reason": "not_found",
                "suggested_targets": self.suggest(edge.text, choices),
            }
            for edge in self._graph.broken_refs()
        ]

    @staticmethod
    def suggest(link_text: str, choices: dict[str, str]) -> list[dict[str, Any]]:
        if not link_text or not choices:
            return []
        # rapidfuzz ships `WRatio` as an overloaded function, and its own `_Scorer`
        # protocol accepts only a plain callable — no checker can match an overload set
        # against it. The call is rapidfuzz's documented shape; covered by the tests.
        matches = process.extract(  # pyrefly: ignore[no-matching-overload]
            link_text, choices, scorer=fuzz.WRatio, limit=_SUGGEST_LIMIT
        )
        return [{"uri": uri, "score": round(score / 100.0, 3)} for _label, score, uri in matches if score >= _SUGGEST_CUTOFF]

    # --- search ------------------------------------------------------------

    async def ensure_search(self, guard: WriteGuard) -> None:
        """Build a cold search index off the event loop, serialized with every write.

        The write guard, not the write scope: the scope refuses a read verb, and a build
        touches no vault path, so there would be nothing to commit. The build runs on its
        own cursor in one transaction, so reads on the loop keep being served meanwhile.
        A warm index costs one marker read here. Call it before :meth:`search`.
        """
        if self._search is None or self._indexes is None or self._search.is_built():
            return
        async with guard:
            await to_thread_joined(self._indexes.ensure)

    def search(
        self,
        query: str,
        limit: int = 8,
        *,
        kinds: Collection[str] | None = None,
        mode: SearchMode = "hybrid",
        query_vector: list[float] | None = None,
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
        named = self._named(query, kinds) if mode == "hybrid" else []
        return run_search(self._search, query, limit, kinds=kinds, mode=mode, named=named, query_vector=query_vector)

    def _named(self, query: str, kinds: Collection[str] | None) -> list[Hit]:
        from a2kay.services.search.query import Hit  # noqa: PLC0415 — see `search`

        nodes = self._graph.nodes_named(query.strip())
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


def _summary(node: Node) -> EntitySummary:
    when = format_interval(node.when_lo, node.when_hi) if node.when_lo and node.when_hi else None
    return EntitySummary(
        uri=node.uri,
        type=node.type,
        id=node.id,
        title=node.title,
        path=node.path,
        derived_from=node.derived_from,
        when=when,
        when_source="created" if node.when_source == "created" else None,
    )


__all__ = ["Retrieval", "ref_to_uri"]
