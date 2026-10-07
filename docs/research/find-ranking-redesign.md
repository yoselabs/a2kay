# find ranking: drop the every-word tier

Status: built 2026-10-08 (openspec `find-one-ranking`). Bead a2kay-t053. Builds on `retrieval-beyond-qmd.md`,
`retrieval-frontier.md`, `chunking.md`.

## 1. The failure

`find(text=…)` ranks in tiers: `name`, then `text` (every query word somewhere in the entity, `index.py`
`SearchStore.matches`, AND across the whole entity by design), then `related` (RRF of OR-BM25 + cosine +
graph, cross-encoder rerank), which only fills the page after the text rows.

On the real vault (7.4k entities, 124.7k chunks, 3.2k artifacts) long documents — source lists, analyses,
registers — hold almost every common word, so they fill the text tier and push meaning matches off the page.

Probe, copy of the live vault, 8 paraphrased questions, 2 targets (one pass, queries written by us):

| ordering | target in top 10 | target in top 20 |
|---|---|---|
| today (`find`, limit 20) | 2/8 | 3/8 |
| related tier alone (fused, then reranked) | 5/8 | 6/8 |
| AND inside one chunk | 0 hits for 7 of 8 queries — the tier empties, so the page becomes the related tier |  |

The reranker moved the target down in 2 of 8 queries (fused #11 → #28, #5 → #10). Scripts:
`~/Documents/Drop/kb-compare/probe_find.py`, `rank_variants.py` (real data, not in the repo).

The retrieval eval (`tests/retrieval_eval`, 378 fictional entities, no long word-soup documents) scores
paraphrase at 0.84 and cannot see this (a2kay-p0h0.10).

## 2. What others do

| system | all-words first? | unit of the AND | fusion | exact names |
|---|---|---|---|---|
| qmd (tobi/qmd @93d211f) | no tier; AND-BM25 is one list, capped at 20 docs | whole doc, but capped | RRF k=60, original-query lists weight 2, top-rank bonus on every list | phrases for separator terms; title weight 4.0 |
| GBrain (garrytan/gbrain @a865f8f) | no | **one chunk**; OR retry only votes when vectors are empty | page-level RRF k=60, then cross-encoder | exact-lookup tier for identity pages, title/alias boost |
| Elasticsearch, Vespa, Azure, Weaviate, Algolia Neural, Letta, Graphiti | no | per document or per passage (Vespa `elementwise(bm25)`) | RRF or normalized linear blend | boost or pin |
| Meilisearch, Algolia keyword | yes (`words` rule first) | short records by design; both tell users to split long pages | — | — |

- **GBrain measured our failure**: with loose lexical rows voting, hybrid recall_all@5 fell to 51.3% vs
  93.8% vector-only (`src/core/types.ts#L834-L846`). Its fix: chunk-level AND, OR rows dropped when vectors
  work.
- **LLM query expansion hurts where measured**: GBrain LongMemEval 95.5% → 54%; MadAppGang −32% quality,
  p95 > 20 s. qmd ships a 1.7B expander with no retrieval eval.
- **Long documents**: best-passage scoring (MaxP, Dai & Callan) and local proximity (Tao & Zhai) help most
  on long documents; whole-document AND is the outlier.
- **Counts** stay separate from ranking elsewhere (Elasticsearch `track_total_hits`, Azure count modes).

### 2.1 Agent-memory servers (second pass)

| system | retrieval | writes | verdict for a2kay |
|---|---|---|---|
| Basic Memory (@c95edb0) | FTS + chunk vectors, fused `max + 0.3·min` (RRF dropped in v0.19.0); lexical top hit always ≥ 1.0, vector-only < 1.0 — **our bug, built in** (inferred from `search_reader.py#L286-L331`) | 6 patch ops incl. `find_replace` with `expected_replacements`; dangling links accepted | ✅ heading-aware ~900-char chunks that never cut a `[[link]]`; ✅ reranker input = best chunk first, capped 2,000 chars (their sweep: no loss vs uncapped); ❌ its fusion |
| mem0 (@b7ad69a) | only the vector leg admits candidates; BM25 and entity matches add to their score | LLM, add-only | untested: the vector gate is the opposite of our bug — A/B it |
| Zep (product) | BM25 + cosine + BFS, RRF default | LLM extraction | ✅ query length cap, result character budget |
| Cognee, MemOS, Supermemory | vector lanes / LLM rewrite / closed | LLM | ❌ — benchmark claims self-reported or tuned on their own test set |
| MCP `memory` server | substring | refuses edges to missing entities | ❌ toy |

None of them measures whether links help retrieval.

Personal-KB apps (Khoj @ae229ca, Smart Connections, Obsidian Copilot @41b46b8, Reor, AnythingLLM, SiYuan
@fb3355f): none fuses lexical and vector into one ranking — vector-only, one-or-the-other, or keyword counts
inside vector hits. None publishes an eval. SiYuan orders by a fixed ladder ending in a substring tier (our
failure again). Worth copying: Obsidian Copilot loads `[[note]]` mentions as a separate pinned channel
(exact names outside the ranking); Khoj prefixes chunks with their heading (a2kay already does).

### 2.2 Graph-RAG and agent code search

- **Graphs built by an LLM** (GraphRAG, LightRAG, HippoRAG 2, RAPTOR) win multi-hop and summary
  questions and lose fact lookups; GraphRAG costs 39k–331k prompt tokens per query and thousands of seconds
  to build (Xiang 2506.05690, Han 2502.11371 — measured).
- **Human-made links** were never tested inside such a pipeline. Nearest evidence (MDR, Wikipedia
  hyperlinks): links lift a keyword retriever a lot (recall@10 29.1 → 50.0) and add almost nothing on top of
  dense retrieval. → ❌ links as a ranking signal until our own eval shows a gain; ✅ links for edit safety
  and navigation, where the files-vs-a2kay test saw them pay.
- **Files vs index, same corpus**: grep beat vectors when results were inline (LongMemEval, 2605.15184),
  vectors won when results had to be read from files; an index-backed agent beat a grep sub-agent 65.2% vs
  46.2% at 2.3× lower cost per correct answer (SWE-QA). How results are delivered moves scores as much as
  the retriever.
- **Result size**: the SWE-QA winner returned ~500-token chunks, top 10 (~5k tokens per call). a2kay's
  `find` returned 17.8 KB for 20 rows (~4.5k tokens) — about the same, not three times it (an earlier
  reading of 15 KB as per-hit was wrong). The files-vs-a2kay cost gap came from extra `find` calls when
  ranking missed, not from row size. Built: default `limit` 10 for a text page (11.7 KB, of which
  1.5 KB is the cursor carrying the head).

### 1.1 Real-vault eval, 40 questions (2026-10-07)

40 questions over the vault copy, written by an agent that read each target (local only:
`~/Documents/Drop/kb-compare/search-eval/`). Cells: top-1 / top-10 / top-20 of n, MRR@20. Local variants
have no graph leg; `served` does.

| slice | served (today) | related | fused | fused+rr | vecgate (mem0) | vecgate+rr |
|---|---|---|---|---|---|---|
| all (40) | 20 / 31 / 35 · 0.60 | 22 / 31 / 35 · 0.64 | 23 / 33 / 34 · 0.67 | **26** / 33 / 35 · **0.71** | 26 / 33 / 34 · 0.70 | 26 / 34 / 35 · 0.71 |
| exact + keyword (11) | 11/11 · 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| paraphrase-body (10) | 4 / 6 / 9 · 0.48 | 0.70 | 0.74 | 0.74 | **0.83** | 0.74 |
| paraphrase-title (10) | 4 / 9 / 9 · 0.57 | 0.62 | 0.68 | 0.62 | 0.68 | 0.62 |
| crosslingual (4) | 0.54 | 0.21 | 0.33 | **0.69** | 0.42 | 0.69 |
| multihop (5) | 0 / 1 / 2 · 0.06 | 0.07 | 0.07 | 0.22 | 0.07 | 0.23 |

- The fix is real and smaller than the 8-query probe implied: +6 at top-1, +0.11 MRR, **no change at
  top-20**. The every-word tier reorders rather than loses: the target is usually on the page, lower.
- The gain sits in paraphrase-body (0.48 → 0.74–0.83).
- The reranker helps crosslingual (0.33 → 0.69) and hurts some paraphrases (q26 #2 → #16, q31 #3 → #7).
- One loss: q19 is #1 today (whole-entity AND was right) and missing from every fused variant.
- **Multihop fails everywhere** (MRR ≤ 0.23), `served` included, which has the graph leg. The graph is not
  paying in search.
- Exact and keyword questions are at ceiling in every variant, so they do not separate designs.
- Limits: 40 questions, one writer who read the targets (biased toward shared words), one pass. A 2–3
  question difference is noise.

### 1.2 Built (2026-10-08)

Same 40 questions against the built server, reranker warm: first row **26** of 40 (was 20), top-10 32
(was 31), top-20 35 (same), MRR **0.71** (was 0.60); paraphrase-body 0.48 → 0.71, crosslingual 0.54 →
0.58, multihop 0.06 → 0.22. The committed fictional eval is flat overall (0.880 → 0.881; recency −2.1
from one query), see `retrieval-eval-baseline.md`.

## 3. Verdict on the current design

The premise — "an entity holding every word is a trustworthy match, so show it first" — is **refuted** for
documents longer than a section. It holds only for short records (Meilisearch, Algolia), and the vault's
long artifacts break it. No system surveyed applies an all-words-first rule to whole documents.

## 4. Proposed design

1. **One fused list.** Legs: AND-within-one-chunk BM25 (weight 2, capped), OR-BM25, cosine, graph. RRF,
   one row per entity scored by its best chunk (MaxP). ✅
2. **Rerank the union**, not just the related tier: top 30–50 of the fused list. ✅, with a check: the
   reranker demoted the target in 2 of 8 probes, so measure fused vs reranked on the new eval before
   keeping it on.
3. **Exact names pinned**: a query that is a ref, id, title or alias puts that entity first — the `name`
   tier stays, as GBrain's exact-lookup tier does. ✅
4. **`total` becomes a facet**: the whole-entity every-word count, reported beside the ranking, not used to
   order it. Each row keeps `match` as a label (`name` / `text` / `related`). ✅
5. **The tool description asks for 2–3 phrasings** (in-house: paraphrase nDCG 0.843 → 0.866). Already
   supported by `text` as a list. ✅ cheap.
6. **LLM query expansion**: ❌ — measured harmful twice, seconds of latency.
7. **Embedding model change**: ❌ — measured equal to bge-m3; the model is not the cause.

## 5. Order of work

1. A local real-vault eval (never committed): ~30 questions with targets from the live vault, run against
   a copy, reporting top-10 / top-20 hit rate per variant. Without it, no step below can be shown to help.
2. Add a long-document slice to the committed fictional eval (a2kay-p0h0.10), so CI sees the failure.
3. Steps 1, 3, 4 of §4 together (they change the page shape), then step 2 as a measured switch.
