"""SearchRouter — native hybrid search over the vault (ADR 0023).

One agent-facing ``search`` verb: keyword (BM25) + semantic (vector cosine)
fused by RRF, returning ranked chunks with graph-joinable ``node_uri`` plus
``file``/``line`` so a caller can find-then-read. The index lives in its own
``search.duckdb`` (derived data); a cold index is built on first use — a decision that
belongs to ``IndexSet``, reached through ``Retrieval``, so this is not a third place that
knows how to build one. This is the 6th top-level router (≤6 cap).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from page_tsv import Page

from a2kay.routers import _base as verb
from a2kay.services.audit_middleware import audited
from a2kay.services.indexes import IndexSet
from a2kay.services.retrieval import Retrieval
from a2kay.wire.models import SearchHit, SearchMode

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.search.index import SearchStore


class SearchRouter(verb.Router):
    slug = "search"

    def __init__(
        self,
        *,
        layout: VaultLayout,
        ontology: OntologyStore,
        store: SearchStore,
        graph: GraphStore,
        retrieval: Retrieval | None = None,
    ) -> None:
        super().__init__()
        self._retrieval = retrieval or Retrieval(
            graph=graph,
            search=store,
            indexes=IndexSet.of(layout.vault_root, ontology, graph, store),
        )

    @verb.read(canonical_name_override="search")
    @audited("search.search")
    async def search(self, *, query: str, limit: int = 8, kinds: list[str] | None = None, mode: SearchMode = "hybrid") -> Page[SearchHit]:
        """Search this knowledge base for content matching ``query``.

        Hybrid keyword + semantic retrieval over every markdown file. Returns
        ranked hits with ``file``/``line`` and a ``node_uri`` that joins to the
        graph (use ``graph_query(backlinks_of=...)`` / ``entity_read`` to go deeper). ``kinds``
        keeps only hits of those entity kinds; ``mode="lex"`` is keyword-only.
        """
        hits = self._retrieval.search(query, limit, kinds=kinds, mode=mode)
        items = [SearchHit(node_uri=h.node_uri, type=h.type, file=h.file, line=h.line, snippet=h.snippet, score=h.score) for h in hits]
        return Page(items=items, next_cursor=None)

    tools = (search,)


__all__ = ["SearchRouter"]
