"""SearchRouter — similarity search for jobs and operators (ADR 0023, mcp-wire-v2 D16).

``search`` stays on the job spoke and the CLI (``a2kay search search``) with ``kinds``,
``mode`` (``hybrid|lex``) and a numeric ``score``, one hit per entity named by ``ref``. It
is off MCP: an agent searches with ``find(text=…)``, which has no score and no mode. The
evidence job reads the score: ``mode="lex"`` is an any-word keyword ranking that never
loads the embedding model.

The verb keeps the event loop free (search-cold-start): a cold build and the query
embedding run in threads, and so do the ranking reads (a2kay-6x01.48).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from async_scope import to_thread_joined

from a2kay.core.call_context import base_visibility, current_call
from a2kay.core.write_guard import WriteGuard
from a2kay.routers import _base as verb
from a2kay.services.audit.middleware import audited
from a2kay.services.indexes import IndexSet
from a2kay.services.search import embed, wants_vector
from a2kay.services.search.retrieval import Retrieval
from a2kay.wire.models import SearchMode, SearchPage

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout
    from a2kay.services.graph.store import GraphStore
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.search.index import SearchStore


class SearchRouter(verb.Router):
    """Find entities by text: keyword ranking alone (`lex`), or with semantic ranking (`hybrid`)."""

    slug = "search"
    group_description = "Find entities by text: keyword ranking alone (`lex`), or with semantic ranking (`hybrid`)."

    def __init__(
        self,
        *,
        layout: VaultLayout,
        ontology: OntologyStore,
        store: SearchStore,
        graph: GraphStore,
        retrieval: Retrieval | None = None,
        guard: WriteGuard | None = None,
    ) -> None:
        super().__init__()
        # The process-wide write guard: a cold build writes the search sidecar, so it
        # waits for, and holds off, every other writer of it.
        self._guard = guard or WriteGuard()
        self._store = store
        self._retrieval = retrieval or Retrieval(
            graph=graph,
            search=store,
            indexes=IndexSet.of(layout.vault_root, ontology, graph, store),
        )

    @verb.read(name="search_search", surfaces=("cli", "api"))
    @audited("search.search")
    async def search(self, *, query: str, limit: int = 8, kinds: list[str] | None = None, mode: SearchMode = "hybrid") -> SearchPage:
        """Search this knowledge base for ``query``; one hit per entity, best first, with a score.

        Every word must occur somewhere in the entity; ids, dates and quoted phrases match
        whole. ``match`` says how a hit matched (``name``, ``text``, ``related``); ``total``
        counts the name and text matches. ``kinds`` keeps only those kinds; ``mode="lex"``
        is an any-word keyword ranking.
        """
        with self._retrieval.finds.running():  # the background embedding pass waits while a search runs (ADR 0073)
            await self._retrieval.ensure_search(self._guard)
            # Embed only a word query over embedded chunks, and off the loop: an id, date or
            # phrase is matched whole, and while serve is still warming there is nothing to
            # rank a vector against, so neither loads the model.
            wanted = await to_thread_joined(lambda: wants_vector(self._store, query, mode))
            vector = await to_thread_joined(lambda: embed.embed_query(query)) if wanted else None
            # A job (the evidence matcher) sees normal only; the CLI everything (entity-sensitivity D6).
            visibility = base_visibility(current_call())

            def rank() -> SearchPage:
                found = self._retrieval.search(query, limit, kinds=kinds, mode=mode, query_vector=vector, visibility=visibility)
                return SearchPage(items=self._retrieval.hits(found.hits, visibility=visibility), next_cursor=None, total=found.total)

            return await to_thread_joined(rank)


__all__ = ["SearchRouter"]
