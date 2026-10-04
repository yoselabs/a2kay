## Context

`03-search.md` §5.3 designed this; a spike built it on today's `search` verb and measured it
on the cold-vault bench fixture (890 entities, 2,199 chunks). The spike branched before
search-cold-start; this change is the spike merged onto it.

## Decisions

### D1. Exact terms are filtered by regex over BM25 candidates

A conjunctive BM25 query per constraint gives candidates; an RE2 boundary regex over those
candidates only gives `grep -w` semantics. Stopwords are dropped from each constraint first,
because a conjunctive `match_bm25` requires every term and a stopword is never indexed (`the
round` matched nothing). An exact term made only of stopwords (`"the"`) falls back to an
ILIKE plus regex scan.

### D2. AND across the entity, not the chunk

One BM25 query per constraint; the key sets are intersected per entity (its `node_uri`, or the
file when it has none). A word in the title chunk and another in the body still match.

### D3. Tiers instead of a fused score

`name` first (ref match before title match), then `text` ordered by RRF of BM25 rank and
cosine rank computed over the text set only, then `related` only when the first two are
empty (`related="fallback"`). The spike measured `related="after"` too: on q17 it adds two
calls that never say Fabrikam and breaks every exact-set question. So `fallback` ships;
`after` stays a policy argument, not on the wire.

### D4. The index migrates itself

`fts_version` in `search_meta` is separate from search-cold-start's `built` marker. A
tokenizer change rebuilds the BM25 index only (56 ms on the fixture), not the chunks and not
the embeddings. The build writes both rows in its transaction.

### D5. Merged with search-cold-start

- The verb still runs `ensure_search` first (cold build off the loop, under the guard).
- `query.wants_vector(store, query, mode)` decides whether a query needs a vector: hybrid, a
  word query, and at least one embedded chunk. The verb embeds off the loop only then and
  passes `query_vector`. search-cold-start's downgrade of hybrid to `lex` when nothing is
  embedded is gone: `lex` now means the evidence matcher's any-word ranking, so the downgrade
  would have dropped the tiers. Instead the dense half is skipped: text keeps BM25 order,
  related is OR-BM25 alone.
- `Retrieval.search` does not build; it adds the name tier and hands over `query_vector`.

### D6. `SearchPage` is local

The shelf's `page_tsv.Page` has no `total`, so `SearchPage(Page[SearchHit])` carries it here.
That is the seam mcp-wire-v2 resolves (a shelf evolve, or the v2 envelope).

## Measurements (spike, engine level, median of 7, warm process)

```
query class                      median   tiers
R189 (id)                         8.8 ms  name
2026-09 (date prefix)            14.5 ms  text, total=51
"weekly reports" (phrase)        10.3 ms  text
Fabrikam (word)                  24.5 ms  name + text (+ cosine on the text set)
continuous integration (words)   32.3 ms  text
no text match -> related         38.9 ms  related (OR-BM25 200 + cosine 200)
lex, 4000-char doc (evidence)    10.9 ms  -
FTS rebuild after a write          56 ms
```

End to end over MCP, warm: ids and phrases 27–32 ms (were 30–34), word queries 44–60 ms
(about +20 ms: one conjunctive BM25 per constraint plus cosine over the text set). The first
word query in a cold process pays the model load; ids, dates and phrases never do.

## Risks / gaps

- `matches` groups in Python over every chunk that matches a constraint: fine at 2.2k chunks,
  not measured at K scale (~40k); the prototype's grouped SQL took 11 ms there.
- Non-entity files are still indexed and grouped by file (`node_uri` null).
- No cursor: `limit` only; `total` makes truncation visible.
- A `similar()` spoke verb for the evidence job is deferred; `mode="lex"` is that path and is
  still agent-visible.
- `find("2026-09-14")` now correctly returns sensitive register items that contain the date:
  a sensitivity problem, not a search one.
