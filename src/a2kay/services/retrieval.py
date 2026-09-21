"""``Retrieval`` — the metadata read path, which never opens a file.

The other half of the split :class:`~a2kay.services.entity_store.EntityStore` makes. The
store opens documents; this answers every question the derived indexes already hold, and
opening a file to answer one of them is the defect it exists to remove.

``entity.list`` is the case that named it. Every field it returns — uri, type, id, title,
path — is a ``node`` column, and it was answering by walking every ``.md`` in the vault
and parsing the frontmatter of each row it kept. That is O(vault) disk reads and YAML
parses for a query the index answers with one statement.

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

from typing import TYPE_CHECKING, Any, Literal

from page_tsv import Page
from rapidfuzz import fuzz, process

from a2kay.core import cursor as cursor_codec
from a2kay.core.uri import EntityURI, canonical_id
from a2kay.wire.models import EntitySummary

if TYPE_CHECKING:
    from a2kay.services.graph_store import GraphStore, Node
    from a2kay.services.indexes import IndexSet
    from a2kay.services.search.index import SearchStore
    from a2kay.services.search.query import Hit

_SUGGEST_LIMIT = 3
_SUGGEST_CUTOFF = 60.0  # 0..100 RapidFuzz score


def ref_to_uri(ref: str | None) -> str | None:
    """Resolve a ``type/id`` entity ref to its canonical node URI, or ``None``.

    The id is canonicalized (padding-insensitive) so ``project/0136`` and ``project/136``
    both bind the same node. A ref lacking a ``type/id`` shape raises ``URIError`` from
    :class:`EntityURI`, surfacing as an input error.
    """
    if ref is None:
        return None
    type_, _, id_ = ref.partition("/")
    return str(EntityURI(type=type_, id=canonical_id(id_)))


class Retrieval:
    """Every read a2kay can answer without opening a document."""

    def __init__(self, *, graph: GraphStore, search: SearchStore | None = None, indexes: IndexSet | None = None) -> None:
        self._graph = graph
        self._search = search
        # Needed only to build a cold search index on first use. `IndexSet` owns that
        # decision so there is not a third place that knows how to build one.
        self._indexes = indexes

    # --- paged node queries -----------------------------------------------

    def page(
        self,
        *,
        type_: str | None = None,
        parent: str | None = None,
        backlinks_of: str | None = None,
        outgoing_of: str | None = None,
        where: dict[str, str] | None = None,
        limit: int = 50,
        cursor: str | None = None,
        transitive: bool = True,
        order_by: Literal["uri", "path"] = "uri",
    ) -> Page[EntitySummary]:
        """One page of nodes, keyset-paginated.

        Cursor encoding lives here rather than at the verb: the cursor IS the ordering
        key of the query underneath, so a wire module encoding one was a wire module
        holding a database detail.
        """
        # One extra row decides whether a next page exists, without a second count query.
        nodes = self._graph.query_nodes(
            type_=type_,
            parent_uri=ref_to_uri(parent),
            backlinks_of=ref_to_uri(backlinks_of),
            outgoing_of=ref_to_uri(outgoing_of),
            where=where,
            transitive=transitive,
            limit=limit + 1,
            after_uri=cursor_codec.decode(cursor),
            order_by=order_by,
        )
        has_more = len(nodes) > limit
        window = nodes[:limit]
        next_cursor = None
        if has_more and window:
            last = window[-1]
            next_cursor = cursor_codec.encode((last.path or "") if order_by == "path" else last.uri)
        return Page(items=[_summary(n) for n in window], next_cursor=next_cursor)

    def list_by_type(self, type_: str, *, limit: int = 50, cursor: str | None = None) -> Page[EntitySummary]:
        """``entity.list``'s query: one type, ordered by path.

        Path order, not uri order, because that verb walked the filesystem in path order
        and its cursor has always been a vault-relative path. Ordering the index the same
        way is what lets the verb move here without breaking a cursor a caller is holding.
        """
        return self.page(type_=type_, limit=limit, cursor=cursor, order_by="path")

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
                "link_text": edge.target_name_text or "",
                "reason": "not_found",
                "suggested_targets": self.suggest(edge.target_name_text or "", choices),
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

    def search(self, query: str, limit: int = 8) -> list[Hit]:
        """Hybrid keyword + semantic hits, building the index first if it is cold.

        The build decision is ``IndexSet``'s. It used to be the search verb's — a third
        place that knew how to build an index, beside ``reconcile`` and ``admin.reindex``,
        and the one that would have been missed the next time building changed.
        """
        from a2kay.services.search import search as run_search  # noqa: PLC0415 — pulls the embedding stack; not every Retrieval wants it

        if self._search is None:
            msg = "search is not configured for this instance"
            raise RuntimeError(msg)
        if self._search.is_empty() and self._indexes is not None:
            self._indexes.rebuild()
        return run_search(self._search, query, limit)


def _summary(node: Node) -> EntitySummary:
    return EntitySummary(uri=node.uri, type=node.type, id=node.id, title=node.title, path=node.path or "")


__all__ = ["Retrieval", "ref_to_uri"]
