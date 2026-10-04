## 1. Tests first

- [x] 1.1 Query parse: words, ids, dates, quoted phrases (`tests/services/search/test_match.py`)
- [x] 1.2 `R189` finds its research and not the genotype rows; `2026-09` and `"quoted phrase"` match whole
- [x] 1.3 Every word must occur in the entity, across its chunks; one hit per entity with `match` and `hits`; `total` exact past `limit`
- [x] 1.4 The name tier: a ref, id, title or alias match comes first
- [x] 1.5 An identifier-only query never embeds (embedder patched to raise)
- [x] 1.6 Related only when nothing matched by name or text; `related="after"` available as a policy
- [x] 1.7 An index built with the old tokenizer rebuilds its BM25 index on the next read
- [x] 1.8 On an unembedded index a word query keeps its tiers and never loads the model; related is OR-BM25 alone
- [x] 1.9 The router returns `SearchPage` with `match`, `hits`, `total`; an alias or ref is a name hit ahead of text hits

## 2. Implementation

- [x] 2.1 `services/search/match.py`: `parse`, `boundary_pattern`, `fts_terms`, `FTS_IGNORE`
- [x] 2.2 `SearchStore`: digit-keeping FTS, `fts_version`, `matches`, `lex_groups`, `cosine_by_key`, `keys_of`
- [x] 2.3 `query.search`: tiers, `wants_vector`, `query_vector`; `mode="lex"` as `_similar`
- [x] 2.4 `GraphStore.nodes_named`; `Retrieval._named`
- [x] 2.5 `SearchRouter.search`: `ensure_search`, embed off the loop only when `wants_vector`; `SearchPage`
- [x] 2.6 Wire `SearchMatch`, `SearchHit.match/hits`, `SearchPage`; spoke rehydration in `jobsdk/ctx.py`
- [x] 2.7 Bench: `CAPABILITIES += {exact-search, entity-hits}`; p01 no longer needs `sensitivity`
- [x] 2.8 `make check` green; `openspec validate search-matches --strict`
