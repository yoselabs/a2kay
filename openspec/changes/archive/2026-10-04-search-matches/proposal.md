## Why

The agent review found search unusable for the questions agents ask most
(`docs/research/mcp-feedback/03-search.md`, `00-verified-facts.md`):

- The FTS index used DuckDB's English-prose defaults, which strip digits: `R189` became the
  stopword `r`, so the research it names was unfindable while genotype rows (`rs1805009` →
  `r`) matched it. `2026-09` produced no token at all. Quotes were stripped; several words
  were OR'd.
- Hits were chunks: RRF over the top 20 chunks per leg, no grouping by entity, no total, at
  most 20 results whatever `limit`, and a score (0.0125–0.033) that says nothing.
- A query for "calls mentioning Fabrikam" returned calls that never say Fabrikam, because the
  dense leg adds whatever is semantically near.

## What Changes

- The FTS index keeps digits (`ignore='(\.|[^a-z0-9])+'`); porter stemming and English
  stopwords stay. An `fts_version` row in `search_meta` marks the tokenizer config; an index
  built under another one reads as stale and its BM25 index is rebuilt on the next lexical
  read (no re-embedding).
- A query is parsed into words and exact terms. An exact term is an id (has a digit or an
  inner `/ - _ . :`) or a quoted phrase; it matches whole, as `grep -w` would.
- Hybrid `search` returns one hit per entity in three tiers, each hit labelled `match`:
  - `name`: the query is the entity's ref, id, title or alias (the graph's `node_key`);
  - `text`: every word and every exact term occurs somewhere in the entity; `hits` counts
    the matching passages; ordered by RRF of BM25 rank and cosine rank over that set only;
  - `related`: OR-BM25 plus cosine, only when nothing matched by name or text.
- `total` counts the name and text matches exactly, whatever `limit` keeps. No 20-per-leg cap.
- An identifier-only or all-quoted query never embeds and never gets a related tier.
- Until any chunk is embedded (search-cold-start's warm service still running), a word query
  keeps its tiers without the model: the text tier keeps its BM25 order and related is
  OR-BM25 alone.
- `mode="lex"` keeps its meaning for the evidence matcher: any-word BM25, now one hit per
  entity, `score = 1/(61+rank)` as before.
- Wire: `SearchHit` gains `match` and `hits`; the verb returns `SearchPage`, a `Page` with
  `total`. `score` stays. The spoke rehydrates `SearchPage`, so a job's `ctx` gets the same
  type in-process and over the spoke.

## Capabilities

### New Capabilities

### Modified Capabilities
- `vault-search`: tiered, entity-grouped matches with exact ids, dates and phrases; a
  digit-keeping keyword index that migrates itself.

## Impact

- New `services/search/match.py`; `services/search/index.py` (FTS options, `fts_version`,
  `matches`, `lex_groups`, `cosine_by_key`, `keys_of`); `services/search/query.py` (tiers,
  `wants_vector`); `services/retrieval.py` (name tier); `services/graph_store.py`
  (`nodes_named`); `routers/search.py`; `wire/models.py` (`SearchMatch`, `SearchHit.match/hits`,
  `SearchPage`); `jobsdk/ctx.py`.
- Additive on the wire. mcp-wire-v2 keeps the breaking part (drop `score`/`mode`, merge into
  `find`).
- Bench: q17 (calls mentioning Fabrikam) and p01 (`R189` probe) now pass; `CAPABILITIES`
  gains `exact-search` and `entity-hits`.
