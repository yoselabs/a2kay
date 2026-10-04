# Spike — search-matches (03-search §5.3 on today's `search`)

Branch `spike/search-matches` (commit `394071a`, not pushed), worktree
`.claude/worktrees/agent-a9a7ef593149cd8ea`. Based on `main` + `bench/cold-vault-slice-1`.
`make check` green: 2041 passed, 4 xfailed.

## Verdict

03's engine design holds. On the cold-vault fixture it fixes the R189 collision and the
Fabrikam over-match. Id, date and phrase queries take 10-15 ms and never load the model.
The cost is small. One open decision now has evidence: showing `related` after `text`
(03 §7 Q2 = "yes") breaks every exact-set contract.

## What landed

| Item (03 §5.3) | Where | Note |
|---|---|---|
| Digit-keeping FTS | `index.py _refresh_fts` | `ignore='(\.|[^a-z0-9])+'`. Porter and stopwords stay. |
| Index migration | `index.py _fts_is_dirty` | An `fts_version` row in `search_meta`. If the row is missing or different, the index counts as dirty and rebuilds on the next read (56 ms on the fixture). Tested by rebuilding an index with the old defaults. |
| Query parse | new `search/match.py` | `{words, exact}`. An id has a digit or an inner `/ - _ . :`. Quoted phrases are exact. `is_identifier` = no words. |
| grep -w filter | `index.py matches/_bm25_groups` | Conjunctive BM25 gives candidates, then an RE2 boundary regex over those candidates only. Stopwords are dropped from each constraint first. Needed because a conjunctive `match_bm25` requires a stopword that is never indexed, so `the round` matched nothing. |
| AND across the entity | `index.py matches` | One BM25 query per constraint. The key sets are intersected per entity: the node_uri, or the file when there is no entity. |
| One hit per entity | `query.py` | Returns `match` (`name`, `text` or `related`) and `hits` (matching chunks). `total` = name + text, exact. No 20-per-leg cap. |
| Name tier | `GraphStore.nodes_named`, `Retrieval._named` | `lower(key)=lower(resolution_key(q))` on `node_key`. A ref match comes first, then by title. Honours `kinds` and skips `ask`. |
| Identifier routing | `query.search` | Identifier-only or all-quoted queries never call `embed_query`. Tests make the embedder raise to prove it. |
| Text-tier order | `query._fuse_text` | RRF of BM25 rank and cosine rank, computed over the text set only. |
| Wire | `SearchHit.match/hits`, `SearchPage(Page[SearchHit]).total` | `score` kept. `SearchPage` is a local `Page` subclass because the shelf's `page_tsv.Page` has no `total`. That is a shelf-evolve seam for mcp-wire-v2. |
| Evidence matcher | `mode="lex"` -> `query._similar` | Any-word BM25, one hit per entity, `score = 1/(61+rank)`, the same number as before. The job and both ctx backends are unchanged, and `test_match_evidence` passes. |

## Benchmark (tests/contracts, cold vault)

| Case | Before | After | Why |
|---|---|---|---|
| q17 calls mentioning Fabrikam | xfail: 7 refs, 1 call never says Fabrikam | **XPASS** -> passes: exactly 6, one row each | AND + `related` only as a fallback |
| p01 `R189` probe | xfail: 4 genotype `register_item`s + canaries in the top 8; the target `research/126` was not in the top 8 at all | **XPASS** -> passes: `[research/126]` only, no leak | `r189` and `rs1189` are separate terms now, and there is no vector leg on an id |
| q03 open R189 | xfail | xfail (`aliases`) | The `_legacy` shim refuses `read("R189")` before any search runs. This is a `read` gap, not the engine. `find("R189")` already returns `research/126` as `name` |
| q05 claims on CI | pass | pass | exactly 3 `text` hits |

Ratchet: `CAPABILITIES += {exact-search, entity-hits}`. p01's `needs` dropped
`sensitivity`, because the collision closed on exact search alone.

**The genotype collision is gone. Sensitivity is still needed.** `find("2026-09-14")` now
returns 7 sensitive `register_item`s, because that date really occurs in them. This is a
correct match that needs the sensitivity filter. It is a new probe for the sensitivity
topic, not a search bug.

**Q2 evidence.** `find("Fabrikam", type=call, limit=8)` with `related="after"` returns the
6 text hits plus 2 related calls. Neither related call says Fabrikam. q17's `refs_set` then
fails. Shipped default: `fallback` (related only when there are no name or text hits).
Choosing `after` means every exact-set question must also read `match`.

## Latency (fixture: 890 entities, 2199 chunks; engine level, `Retrieval.search`, median of 7, warm process; MCP adds ~20 ms)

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

- Cold process: `R189`, `2026-09` and the phrase take 11-16 ms as the first call. The
  first word query pays the model load: 25-38 s on this machine. That cost was paid
  before the spike for every query, including ids.
- End to end through the MCP client, warm, before -> after:
  - every query before: 30-34 ms
  - ids and phrases after: 27-32 ms
  - word queries after: 44-60 ms (`Fabrikam` 48, `continuous integration` 52,
    `agent skills packaging` 52-60)

  Word queries are about +20 ms. The cause is one conjunctive BM25 per constraint plus
  cosine over the text set. Everything stays under 100 ms.
- The index migration was proven live, not only by the unit test. The `before/`
  search.duckdb was built by the old code and reopened by the new code. The
  `fts_version` mismatch triggered the rebuild, and `R189` returned `research/126`.

## Gaps and follow-ups

- Non-entity files are still indexed and grouped by file (03 item 4 is not done).
  `node_uri` is null on those hits.
- No cursor: `limit` only. `total` makes truncation visible.
- `Retrieval.similar()` as its own spoke verb (03 §5.3.5) is deferred. `mode="lex"` is that
  path for now, and it is still agent-visible.
- An exact term made only of stopwords (`"the"`) falls back to an ILIKE plus regex full
  scan. This is rare and untested at scale.
- The `matches` grouping runs in Python over every chunk that matches a constraint. That
  is fine at 2.2k chunks. Measure it at K scale (~40k chunks) before landing. The
  prototype's grouped SQL took 11 ms there.
- Snippet: a window around the first exact match, or the first stem-prefix match of a
  word.
- `sort` + `text` (03 §5.1) is not done.
