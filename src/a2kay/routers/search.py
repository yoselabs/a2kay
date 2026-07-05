"""SearchRouter — native hybrid search over the vault (ADR 0023).

One agent-facing ``search`` verb: keyword (BM25) + semantic (vector cosine)
fused by RRF, returning ranked chunks with graph-joinable ``node_uri`` plus
``file``/``line`` so a caller can find-then-read. The index lives in its own
``search.duckdb`` (derived data); first call lazily builds it if empty so cold
start stays fast. This is the 6th top-level router (≤6 cap).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import a2kit
from a2kit.packages.formatter.response import Page

from a2kay.core.audit_middleware import audited
from a2kay.routers.responses import SearchHit
from a2kay.services.search import search as run_search
from a2kay.services.search.index import SearchStore

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout
    from a2kay.services.ontology_store import OntologyStore


class SearchRouter(a2kit.Router):
    slug = "search"

    def __init__(self, *, layout: VaultLayout, ontology: OntologyStore, store: SearchStore) -> None:
        super().__init__()
        self._layout = layout
        self._ontology = ontology
        self._store = store
        self.audit = None  # set by app wiring if audit is enabled

    @a2kit.read(canonical_name_override="search")
    @audited("search.search")
    async def search(self, *, query: str, limit: int = 8, scope: str | None = None) -> Page[SearchHit]:  # noqa: ARG002 — scope is a reserved public param (filtering lands v0.1+)
        """Search this knowledge base for content matching ``query``.

        Hybrid keyword + semantic retrieval over every markdown file. Returns
        ranked hits with ``file``/``line`` and a ``node_uri`` that joins to the
        graph (use ``graph.backlinks`` / ``entity.read`` to go deeper). ``scope``
        is reserved for subgraph-restricted search (best-effort in v0.1).
        """
        if self._store.is_empty():
            self._store.build(self._layout.vault_root, self._ontology.schemas)
        hits = run_search(self._store, query, limit)
        items = [
            SearchHit(node_uri=h.node_uri, type=h.entity_type, file=h.file, line=h.line, snippet=h.snippet, score=h.score) for h in hits
        ]
        return Page(items=items, next_cursor=None)

    tools = (search,)


__all__ = ["SearchRouter"]
