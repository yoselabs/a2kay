# Retrieval beyond qmd: a target pipeline for fuzzy questions

Status: research + design, 2026-10-05. Nothing here is built; it feeds an OpenSpec change.

Read for this: `src/a2kay/services/search/{chunk,embed,index,match,query}.py`,
`services/retrieval.py`, archived changes `2026-10-04-search-matches`, `2026-10-05-sqlite-search`,
`2026-10-05-mcp-wire-v2`, bead `a2kay-3km` (`consult`), ADR 0042, `tests/contracts/test_mcp_tool_list.py`,
`tests/coldvault/`. qmd read at **v2.8.3** (2026-08-16; the brief says v2.5). GitHub releases published since 2.1.0 are 2.5.1–2.5.3 and
2.8.3; of those, only 2.5.x touched ranking (RRF lists weighted by query type, #591): `src/store.ts`, `src/llm.ts`, `src/mcp/server.ts`, CHANGELOG, README.

Verdict in one screen:

- a2kay already beats qmd on **exact** questions (ids, names, aliases, dates, phrases, filters,
  counts, graph). It loses on **fuzzy** ones: English-only embedder, English-only stemming, no
  reranker, no rewriting, chunks with no entity context, and a tool whose rows are entities, not
  passages.
- Target: a new read tool **`recall(question, …)`** that returns passages grouped by entity, each with
  kind, title, `section` and graph neighbours. Pipeline: entity linking from the graph → BM25
  (EN porter + RU snowball) + multilingual dense → graph leg (personalized PageRank over the
  existing typed links) → RRF → cross-encoder rerank of the top 40 → deterministic corrective
  widening → shaping.
- Query rewriting lives in the **caller** (typed sub-queries + `intent`, the way qmd's own MCP tool
  already works), not in a server-side generative model: ADR 0042 §5 keeps the engine model-free,
  and the evidence says LLM expansion hurts strong retrievers on knowledge the LLM lacks.
- Every stage must earn its place on a new fictional EN/RU fixture with graded qrels
  (nDCG@10, Recall@20, MRR@10) before it ships.

---

## 1. qmd's pipeline, precisely, and where a2kay stands

### 1.1 qmd v2.8.3, `query` (hybrid) path

| stage | what qmd does | source |
|---|---|---|
| storage | one SQLite file; `documents_fts` = FTS5 over `(filepath, title, body)`, `tokenize='porter unicode61'`, **document-level**; vectors per chunk in `vectors_vec` (sqlite-vec); `llm_cache` for expansion/rerank | `db.ts`, `store.ts` |
| chunking | 900 tokens (≈3,600 chars), 15 % overlap (135 tok); cut at the best break point within a 200-token window (heading 50–100, code fence 80, blank line 20, newline 1); tree-sitter for code since 2.1 | `store.ts` L114–120, README |
| doc format for embedding | embeddinggemma: `title: {title} \| text: {chunk}`; query `task: search result \| query: {q}`. Qwen3-Embedding: raw doc, instruct-format query | `llm.ts` L96–118 |
| models (GGUF, node-llama-cpp, Metal) | embed `embeddinggemma-300M-Q8_0` (~300 MB); rerank `qwen3-reranker-0.6b-q8_0` (~640 MB); expansion `qmd-query-expansion-1.7B-q4_k_m` (~1.1 GB, GRPO-tuned since 0.8.0). `QMD_EMBED_MODEL` swaps in Qwen3-Embedding-0.6B "for non-English collections" | `llm.ts` L280–312, CHANGELOG |
| BM25 | `bm25(documents_fts, 1.5, 4.0, 1.0)` = filepath 1.5, title 4.0, body 1.0; score normalised `\|x\|/(1+\|x\|)` | `store.ts` L4129, L4171 |
| strong-signal shortcut | BM25 probe first; if top ≥ 0.85 **and** top − second ≥ 0.15, skip expansion. Disabled when `intent` is given | `store.ts` L426–429, hybridQuery |
| expansion | 1.7B model emits typed variants: `lex` → FTS only, `vec`/`hyde` → vector only; original query → both | CHANGELOG 0.9.0, hybridQuery |
| fusion | weighted RRF, k=60, `w/(k+rank+1)`; original-query lists weight 2.0, expansions 1.0; top-rank bonus +0.05 (rank 1), +0.02 (ranks 2–3) | `store.ts` L4680–4783, L5554 |
| rerank | top **40** fused docs (`RERANK_CANDIDATE_LIMIT`; README still says 30); per doc the chunk with most query-keyword overlap (intent terms weight 0.5) is reranked, never the whole body; context 4,096 tokens | `store.ts` L432, L5580+ |
| blending | `blended = w·(1/rrfRank) + (1−w)·rerank`, w = 0.75 (ranks 1–3), 0.60 (4–10), 0.40 (11+) | `store.ts` L5817–5822 |
| output | dedup by file, `minScore` (default 0), limit; 300-char snippet with absolute line numbers; path `context` strings returned beside results | `mcp/server.ts`, README |
| `intent` | free text that disambiguates; weighs chunk choice (0.5), snippets (0.3), passed to expansion and rerank; never searched on its own | `store.ts` L5331–5335 |
| MCP | tools `query`, `get`, `multi_get`, `status`, `metadata`. `query` takes **either** `query` (server expands) **or** `searches: [{type: lex\|vec\|hyde, query}]` (1–10, first gets 2×) written by the caller, plus `intent`, `collections`, `filter`, `limit`, `minScore`, `candidateLimit` (40), `rerank` (true) | `mcp/server.ts` L291–396 |

Two facts matter for the design:

- **Over MCP, qmd's best path is caller-written rewriting.** Its own instructions tell the agent to
  write `lex`/`vec`/`hyde` sub-queries and always pass `intent`; the 1.7B model runs only for a bare
  `query`. So "qmd rewrites queries" is true for its CLI, half-true for agents.
- qmd's blend weights and bonuses are hand-set; no published evaluation backs them
  (`qmd bench` exists since 2.1, no numbers published).

### 1.2 a2kay today

- Chunks: heading-split, 1,100-char windows, 150 overlap (≈1/3 of qmd's size); plus one
  **identity chunk** (title + aliases) per entity and one chunk per **inline item** carrying its own
  `node_uri` — already entity-aware at the row level.
- FTS5 per chunk, `porter unicode61 remove_diacritics 2`; English stopwords dropped on the query side.
- Dense: `bge-small-en-v1.5` (384-d), scalar cosine scan via sqlite-vec (36 ms for 21k vectors).
- Tiers, one row per entity: `name` (graph `node_key` + title/alias prefix) → `text` (every word and
  exact term somewhere in the entity, RRF of BM25 rank and cosine rank over that set) → `related`
  (OR-BM25 200 + cosine 200, only when nothing else matched).
- No reranker, no rewriting, no graph signal in ranking.

### 1.3 Where a2kay already beats qmd

| capability | a2kay | qmd |
|---|---|---|
| exact ids, dates, phrases | `grep -w` semantics (`R18` ≠ `R189`, `2026-09` ⊂ `2026-09-14`), never loads a model | BM25 + regex-free phrase; ids split by tokenizer |
| names | `name` tier: ref, id, title, alias, prefix ≥3, from the graph, before the index is built | path/title weight in BM25 only |
| unit of result | the **entity**, with `total` counted exactly and `hits` | the file |
| AND semantics | across the entity's chunks, not one chunk | per doc |
| structure | kind, fields, `where` operators, partial dates, `order`, `facet`, `summary`, `parent`, `backlinks_of`/`outgoing_of` + `edge`, all applied **before** ranking | `collections` + a metadata `filter` AST |
| graph | typed, curated links and containment, `read` returns `links`/`ancestors` | none |
| freshness | per-write reindex in the write's transaction | `qmd update` re-scan |
| privacy of the wire | no paths/scores on MCP | paths, docids, scores |

### 1.4 Where a2kay loses (verified in code)

| gap | evidence | effect |
|---|---|---|
| English-only dense | `embed.py`: `bge-small-en-v1.5` | Russian text and cross-lingual (RU query → EN entity) fall to BM25 alone |
| English-only stemming | `FTS_TOKENIZE` porter; checked: `проект`, `проекта`, `проектом` index as three terms | a Russian word query misses inflected forms; the `text` tier (every word must occur) is brittle in Russian |
| `ё`/`е` not folded | checked: `MATCH 'елка'` does not find `ёлка` (`й` is kept intact, good) | spelling-variant misses |
| word boundary is ASCII | `match.boundary_pattern` uses `[^a-z0-9]`; checked: `boundary_pattern('Москва')` matches inside `Москвач` | Cyrillic exact terms are not `grep -w` |
| English-only stopwords | `stopwords_en.txt`; `_word_pattern` stem heuristic is English-shaped | Russian stopwords become required words in the `text` tier |
| chunks lack context | a body chunk is the raw section text; title/kind/section path not in it | "## Status — blocked on the vendor" does not know which project |
| no reranker | `query.py` | the best passage among 40 candidates is ordered by two rank lists only |
| no rewriting / no intent | `find(text)` takes one string | the caller cannot say "keyword part X, meaning part Y" |
| fuzzy question shape | `text` requires every non-stopword; `related` only when nothing matched | a 10-word question either matches nothing by `text` (falls to `related`) or matches one accidental entity and suppresses `related` entirely |
| rows are entities | `find` returns a 240-char snippet per entity | a "what do we know about X" question needs several passages and their neighbourhood |

---

## 2. Technique survey

Legend: **adopt** = in the target pipeline; **try** = an experiment gated by §5 numbers; **skip** = not now, with the reason.

| technique | what it is | evidence of gain | cost | fit for a2kay | verdict |
|---|---|---|---|---|---|
| Multilingual dense embedder | one vector space for EN+RU (see §2.1) | see §2.1 | 0.3–0.6B params; index re-embed; query embed tens of ms | the gap with the biggest effect for RU and cross-lingual | **adopt** (model picked by E2) |
| Russian lexical stemming | Snowball RU stems in a shadow FTS column; ё→е; Unicode word boundaries; RU stopwords | standard IR practice; FTS5 ships no RU stemmer | pure Python (`PyStemmer`), µs per token; index column ×~1.5 | fixes the `text` tier and BM25 in Russian | **adopt** |
| Cross-encoder reranker | score (query, passage) jointly over the top N | BEIR avg nDCG@10 BM25 0.426 → MiniLM-L12 0.487 → bge-reranker-v2-gemma 0.568 ([reranker BEIR table](https://www.elastic.co/search-labs/blog/elastic-semantic-reranker-part-2)); contextual retrieval failure rate −49 % → −67 % when a reranker is added ([Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval)) | 0.3–0.6B; ~1–3 s for 40 passages on Metal, more on CPU (§3.2) | the owner accepts latency for quality; agent reads top 10 | **adopt** |
| Template contextual chunks | prefix each chunk with `kind · title · parent · section path` before embedding and in a BM25 context column | LLM-written context: −35 % failures (dense), −49 % (dense+BM25); template headers: dsRAG reports gains, not isolated (vendor, unverified) | zero model cost; schema bump → one re-embed | a2kay knows kind, title, ancestors and heading path exactly — it gets most of the context for free | **adopt** |
| LLM contextual retrieval | an LLM writes 50–100 tokens of context per chunk | numbers above ([Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval)); caveats: own benchmark ([Reconstructing Context, 2025](https://arxiv.org/abs/2504.19754)) | one LLM call per chunk (~$1/M doc tokens with caching); breaks "engine model-free" unless run as a budgeted pack job | only if E1's template headers leave context misses | **try late** (as a pack job) |
| Late chunking | encode the whole doc, pool per chunk | BEIR nDCG@10 +1.9 abs avg; shrinks with larger chunks, loses on needle tasks ([Late Chunking](https://arxiv.org/abs/2409.04701)) | needs a long-context mean-pooling embedder; ties us to one family | template headers cover most of it; Qwen3-Embedding pools last token | **skip** |
| HyDE / query2doc (server-side) | embed an LLM-written fake answer / append a pseudo-doc | HyDE DL19 nDCG@10 44.5 → 61.3 over unsupervised Contriever ([HyDE](https://arxiv.org/abs/2212.10496)); query2doc BM25 +3–15 % ([query2doc](https://arxiv.org/abs/2303.07678)) | one generation per query, seconds | harms strong retrievers ([When do generative query expansions fail, 2024](https://arxiv.org/abs/2309.08541)) and fails where the LLM lacks the topic ([LLM-based QE fails for unfamiliar queries, 2025](https://arxiv.org/abs/2505.12694)) — a personal KB is exactly that case | **skip server-side; accept caller-written `hyde`** |
| Query rewriting / typed sub-queries | `lex` / `vec` / `hyde` variants, fused | qmd's design; RAG-Fusion only manually evaluated ([RAG-Fusion](https://arxiv.org/abs/2402.03367)) | free when the caller writes them | the caller is an LLM that knows the conversation; the server does not | **adopt as a parameter** |
| Query decomposition / step-back | split a multi-part question; ask a more abstract one | step-back: MuSiQue +7 %, TimeQA +27 % with PaLM-2L ([Step-Back Prompting](https://arxiv.org/abs/2310.06117)) | extra LLM call + N retrievals | the agent decomposes better and can call `recall` N times | **skip server-side** (caller) |
| Corpus-steered expansion | expand from sentences of the first-pass results | best where the LLM lacks the topic ([Corpus-Steered QE, 2024](https://arxiv.org/abs/2402.18031)) | one LLM call | possible inside `consult`, not the engine | **skip** (consult) |
| CRAG | an evaluator grades retrieved docs; correct / ambiguous / incorrect → refine or re-retrieve | PopQA +19 %, PubHealth +36.6 % over weak 7B RAG; evaluator 84 % accurate, trained per dataset; web fallback ([CRAG](https://arxiv.org/abs/2401.15884)) | a 0.77B evaluator + extra retrieval | the reranker is already a calibrated grader; the corrective action can be deterministic (widen recall), and the caller judges the rest | **adopt the deterministic form** (§3.7) |
| Self-RAG | a fine-tuned generator emits retrieve/relevance/support tokens | PopQA 55.8 vs 51.8 for Llama2-13B+retrieval ([Self-RAG](https://arxiv.org/abs/2310.11511)) | a dedicated fine-tuned 7–13B model | generator-side; a frontier caller does this natively | **skip** |
| GraphRAG (community summaries) | LLM-extracted graph, community summaries, map-reduce global search | comprehensiveness win rate 72–83 % on global sensemaking; 281 min GPT-4 indexing for 1.67M tokens ([GraphRAG](https://arxiv.org/abs/2404.16130)) | huge index-time LLM cost | a2kay already has a curated graph; global summaries belong to `consult` | **skip** |
| LightRAG | KG + vectors, dual-level keys | in HippoRAG 2's table it scores 6.6 avg F1 vs 57.0 for dense ([HippoRAG 2](https://arxiv.org/abs/2502.14802)) | LLM extraction | — | **skip** |
| HippoRAG 2 (PPR over a graph) | personalized PageRank from query-linked nodes over phrase+passage graph | Recall@5 avg 73.4 → 78.2 vs NV-Embed-v2; 2Wiki 76.5 → 90.4; slight gain on simple QA ([HippoRAG 2](https://arxiv.org/abs/2502.14802)) | their cost is LLM OpenIE; **ours is zero** — the graph exists | the mechanism fits a typed curated graph exactly; risk on single-hop ([RAG vs GraphRAG, 2025](https://arxiv.org/abs/2502.11371), [GraphRAG-Bench](https://arxiv.org/abs/2506.05690)) | **adopt as a low-weight leg, gated by E6** |
| RAPTOR | recursive cluster-and-summarise tree | +20 % on QuALITY with GPT-4 ([RAPTOR](https://arxiv.org/abs/2401.18059)); below dense in HippoRAG 2's table | LLM summaries per cluster | containers (`project`, `research`) and `parent` already give the tree; summaries are authored | **skip** |
| Learned sparse (SPLADE family, BGE-M3 lexical weights) | per-term learned weights with expansion, inverted index | MIRACL-ru: BGE-M3 sparse 44.5 vs BM25 25.6, but dense+sparse 69.8 vs dense 70.1 — no gain over a good dense leg ([BGE-M3](https://arxiv.org/abs/2402.03216)); opensearch multilingual doc-only RU 0.658 vs BM25 0.256 | 160M doc encoder, query side inference-free; an inverted table in SQLite (FTS5 bm25 cannot score it) | EN SPLADE is non-commercial and English-only; gain likely absorbed by the multilingual dense leg | **try late** (E7, opensearch multilingual doc-only only) |
| Late interaction (ColBERT, BGE-M3 multi-vector) | per-token vectors, MaxSim | strong on BEIR; storage ~token-count × dim per chunk | 40k chunks × ~300 tokens × 128–1024 d = GBs | storage and scan cost out of proportion at this scale; a reranker gets most of the gain | **skip** |
| Propositions (Dense X) | index atomic LLM-written propositions | Recall@20 +10.1 unsupervised, only +2.7 supervised retrievers ([Dense X Retrieval](https://arxiv.org/abs/2312.06648)) | LLM call per passage | a2kay's `claim`/`signal` kinds are authored propositions already, and inline items are chunks | **skip** (already structural) |
| Chunk size | small for facts, large for context | 64–128 tok best for short facts, 512–1024 for broad ([chunk size study, 2025](https://arxiv.org/abs/2505.21700)) | re-embed per variant | ours ≈ 280 tok, qmd ≈ 900 | **try** (E3: 1,100 vs 2,000 chars vs whole section; small-to-big return) |
| Fusion: RRF vs convex combination | rank fusion vs normalised score mix | convex combination beats RRF in and out of domain, tunable with few labels ([Fusion functions for hybrid retrieval, 2023](https://arxiv.org/abs/2210.11934)) | free | RRF k=60 now; tune once qrels exist | **adopt RRF, try convex** |
| Position-aware blending (qmd) | protect top fused ranks from reranker disagreement | hand-set, unevaluated | free | compare against pure rerank order in E4 | **try** |
| Reasoning rerankers | LLM reasons before scoring (Rank1, ReasonIR) | BRIGHT 13.7 → 27.5 nDCG@10, flat or worse on BEIR, slow ([Rank1](https://arxiv.org/abs/2502.18418)) | 7B+, seconds per passage | the caller reasons | **skip** |
| Agentic retrieval | the LLM issues many searches | BrowseComp-Plus: GPT-5 + BM25 55.9 % vs + Qwen3-Embedding-8B 70.1 % with fewer calls ([BrowseComp-Plus](https://arxiv.org/abs/2508.06600)); tuned BM25 + depth also strong ([Pi-Serini 2026](https://arxiv.org/abs/2605.10848)) | per-call latency × calls | the design target: a fast, filterable, honest tool the agent calls repeatedly; retriever quality still moves results ~15 points | **adopt as the frame** |

### 2.1 Models (multilingual EN+RU, local on Apple Silicon)

Numbers come from different tables; compare within a column only. "MMTEB" = MTEB multilingual v2
mean; "ML-Retr" = the 18-language multilingual retrieval table of the granite r2 release;
MIRACL-ru = nDCG@10.

**Dense embedders**

| model | params | dim / MRL | max tok | license | RU | numbers | runtimes | verdict |
|---|---|---|---|---|---|---|---|---|
| Qwen3-Embedding-0.6B | 0.6B | 1024, MRL 32–1024 | 32K | Apache-2.0 | yes (100+) | MMTEB 64.33, MMTEB retrieval 64.64 | sentence-transformers (torch/MPS), official GGUF Q8 639 MB (`--pooling last`) | **E2 candidate #1** (qmd's own non-English option) |
| granite-embedding-311m-multilingual-r2 (2026-04) | 311M, ModernBERT | 768, MRL to 128 | 32K | Apache-2.0 | yes, "enhanced" | ML-Retr 65.2 | sentence-transformers, ONNX, GGUF | **E2 candidate #2** (half the size) |
| BAAI/bge-m3 | 568M | 1024 | 8192 | MIT | yes | MMTEB 59.56; MIRACL-ru 70.1 dense, 71.7 all modes | FlagEmbedding, sentence-transformers | **E2 candidate #3** (strong RU, one pass gives sparse too) |
| embeddinggemma-300m | 300M | 768, MRL to 128 | 2048 | Gemma terms | yes | MMTEB 61.15; ML-Retr 62.5 | sentence-transformers, GGUF; no fp16 | skip unless D6 relaxes (qmd's default) |
| harrier-oss-v1-270m (2026-04) | 270M, Gemma3-based | 640 | 32K | MIT on the card; base-model terms unclear | yes | MMTEB 66.5; ML-Retr 66.4 (top of that table) | sentence-transformers | try if the license is confirmed |
| multilingual-e5-large-instruct | 560M | 1024 | 512 | MIT | yes | MMTEB 63.22; MIRACL-ru 67.9 | sentence-transformers | fallback |
| gte-multilingual-base | 305M | 768 | 8192 | Apache-2.0 | yes | ML-Retr 57.2 | `trust_remote_code` | skip (weaker) |
| jina-embeddings-v3 / v5-small | v3 unverified / 0.68B | v5: 1024 | v5: 32K | CC-BY-NC-4.0 | yes | v5-small MMTEB 67.0 | GGUF, MLX | skip (non-commercial) |
| bge-small-en-v1.5 (today) | 33M | 384 | 512 | MIT | **no** | — | — | replace |

Speed on Apple Silicon (MLX, measured by third parties): Qwen3-Embedding-0.6B ~44K tok/s batched on
M2 Max; ~2K tok/s single-stream 4-bit on M4. Corpus of ~12M tokens → ~5 min to ~1.5 h depending on
runtime and batching. No measured PyTorch/MPS figures found — E2 measures them.

**Rerankers**

| model | params | license | RU | numbers | run with | verdict |
|---|---|---|---|---|---|---|
| Qwen3-Reranker-0.6B | 0.6B | Apache-2.0 | yes | MMTEB-R 66.36; BEIR 56.28, MIRACL 57.70 (third-party table) | yes/no logits → P(yes); a seq-cls CrossEncoder conversion (Sources); GGUF via `llama-server --rerank` | **E4 candidate #1** (qmd's reranker) |
| bge-reranker-v2-m3 | 0.6B | Apache-2.0 | yes | MMTEB-R 58.36; MIRACL 69.32 (best in the same third-party table) | CrossEncoder, max_length 512 | **E4 candidate #2** (RU may favour it) |
| gte-multilingual-reranker-base | 306M | Apache-2.0 | yes | — | `trust_remote_code` | fast fallback |
| mxbai-rerank-base-v2 | 0.5B | Apache-2.0 | yes (109 langs) | BEIR 55.57 | own package | optional |
| jina-reranker-v2 / v3 | 0.28B / 0.6B | CC-BY-NC-4.0 | yes | v3 BEIR 61.94 | — | skip (license) |
| ms-marco-MiniLM-L6-v2 | 23M | Apache-2.0 | **no** | DL19 74.3 | CrossEncoder | EN-only floor for latency comparison |

Rerank latency for 40 × ~350 tokens (~14K tokens): no measurement found. Bounds from the embedder
rates above: ~0.3 s (batched MLX-class throughput) to ~7 s (single-stream 2K tok/s). E4 measures
torch/MPS and GGUF; the budget line in §3.1 assumes 1–3 s.

**Learned sparse and late interaction**

- BGE-M3 sparse: MIRACL-ru 44.5 vs BM25 25.6 vs its own dense 70.1; dense+sparse 69.8 — **no gain
  over dense on Russian**. Helps long documents (MLDR).
- opensearch-neural-sparse-encoding-multilingual-v1: 160M, Apache-2.0, 15 languages incl. RU;
  **query side is inference-free** (tokenizer + weight table); MIRACL-ru 0.658 vs BM25 0.256. The one
  permissive RU learned-sparse option. Storage: an inverted table `(term_id, cid, weight)`; FTS5's
  bm25 cannot score it.
- English SPLADE (splade-v3) is CC-BY-NC-SA and English-only; no production multilingual SPLADE found.
- Late interaction: the only permissive multilingual option is BGE-M3 multi-vector; 40k × 300 tokens
  × 1024-d fp16 ≈ 25 GB (128-d models ≈ 3 GB, all English or non-commercial). Skip.

**Russian keywords**

- FTS5 tokenizers: unicode61, ascii, porter (English only), trigram (≥ 3-char terms, any language,
  larger index). No ICU, no Snowball built in.
- PyStemmer 3.1.0 (Snowball, includes Russian, BSD/MIT, wheels to Python 3.14): pre-stem into a shadow
  column. A C extension `fts5-snowball` exists but needs a native build and looks lightly
  maintained; APSW allows Python tokenizers but replaces stdlib `sqlite3`.

---


## 3. Target pipeline

### 3.0 Who does what

The split that keeps ADR 0042 §5 ("the engine stays model-free; model calls happen in the host agent
or inside a pack's declared, budgeted step") and still gives rewriting:

| layer | does | never does |
|---|---|---|
| **engine** (`recall`) | non-generative local inference only: embedder, cross-encoder reranker, optional sparse encoder — the precedent `bge-small` already set; deterministic graph, fusion, widening | generate text, call a paid API |
| **caller** (the agent) | rewriting: typed `lex`/`vec`/`hyde` sub-queries, `intent`, decomposition into several calls, judging relevance, deciding to `read` a section | see the index |
| **`consult`** (bead a2kay-3km, a declared budgeted step) | LLM-graded relevance, corpus-steered expansion, synthesis with citations, conflicts and gaps | run inside the engine |

`consult` = `recall` + a stronger model. Build `recall` first; `consult`'s gather step is then one call.

### 3.1 Stages

```
question (+ queries[], intent, filters)
  1 understand   parse words/exact terms · detect script (Latin/Cyrillic) · link entity names from the graph
  2 sparse       BM25 over chunk body (porter) + context column + RU-stem column; per sub-query of type lex
  3 dense        multilingual embedder over contextualised chunks; per sub-query of type vec/hyde
  4 graph        personalized PageRank seeded by linked names + top fused entities, over typed links
  5 fuse         weighted RRF (k=60): original ×2, caller sub-queries ×1, graph leg ×0.5; filters already applied
  6 rerank       cross-encoder over the top 40 chunks (best 2 per entity), blended with fused rank
  7 correct      top reranker probability below τ → one widening pass; label coverage
  8 shape        group by entity, ≤2 passages each, section id, neighbours, coverage label
```

| # | stage | design | models / data | latency budget (M-series, warm; Metal / CPU) |
|---|---|---|---|---|
| 1 | understand | `match.parse` as today; script per token (Cyrillic → RU path); **entity linking**: word n-grams (1–4) of the question matched against `node_key` names (title, alias, id) exactly, then RapidFuzz ≥ 90 on titles of ≥ 2 words; linked entities become seeds and a `name`-strength signal | graph index, RapidFuzz (already a dependency) | 5–15 ms |
| 2 | sparse | three FTS5 columns per chunk: `body` (porter, as today), `ctx` (the template header, weight ~2, as qmd weights title 4.0), `stems` (Python-side Snowball RU + EN stems, `unicode61` only, ё→е folded). Query side: EN + RU stopwords dropped, any-word OR with the 25-rarest cap (D6) for questions, AND kept for `find` | `PyStemmer` (Snowball, includes Russian) | 20–60 ms (measured 25–39 ms for today's word/related queries) |
| 3 | dense | chunk text embedded as `{kind} · {title} · {ancestor titles} · {section path}\n{chunk}`; query with the model's instruction; Matryoshka-truncate if the model allows; vectors kept as a float16 numpy matrix in memory beside the blob column (40k × 1024 × 2 B = 80 MB) | §2.1 pick; today's scan extrapolates to ~180 ms at 40k × 1024 (36 ms × 1.9 × 2.7) — the matrix makes it ~5–15 ms | query embed 15–50 ms / 50–150 ms; scan 5–15 ms |
| 4 | graph | PPR (α = 0.5, 10–20 power iterations) over node→node edges: declared link fields weight 1.0, `contained_in` 0.5 both ways, `mention` 0.3; seeds = linked entities (weight 1.0) + top-10 fused entities (weight by 1/rank). Produces (a) an entity ranking mapped to each entity's best chunk by dense score — the graph leg; (b) the neighbourhood shown in results | graph index (SQLite/DuckDB), scipy sparse or plain Python; few-thousand nodes | 5–20 ms |
| 5 | fuse | weighted RRF over: original lex, original dense (×2), each caller `lex` (BM25 only) and `vec`/`hyde` (dense only) (×1), graph leg (×0.5, tuned in E6); top-rank bonus off until E4 shows it helps. Filters (`type`, `parent`, `where`) narrow candidates **before** every leg, as `find` does. Linked entities pinned into the candidate set | — | < 5 ms |
| 6 | rerank | candidates = top 40 chunks, ≤ 2 per entity; reranker input = template header + chunk; output P(relevant); final = reranker order (E4 compares qmd's 0.75/0.60/0.40 blend) | §2.1 pick | **1–3 s Metal**, 5–10 s CPU for 40 × ~350 tokens (estimate: ~14k tokens through a 0.6B cross-encoder ≈ 17 TFLOP); `rerank=false` skips |
| 7 | correct | if max P(relevant) < τ_low (calibrated on the fixture): one widening pass — candidate pool 40 → 120, graph 2-hop, sparse leg OR without the rare-term cap — then rerank only the new candidates. **Never drops the caller's filters**; instead says so. Label `coverage`: `strong` (≥ τ_high), `partial`, `weak` (still < τ_low after widening) | — | +0.5–2 s, only on weak queries |
| 8 | shape | group by entity in reranked order; ≤ 2 passages per entity (MMR-lite: second passage only if from another section); passage = ~600 chars around the best-scoring sentence of the chunk (small-to-big: the match unit is small, the return unit is the section window); `section` = the outline id `read(ref, section)` takes; ≤ 3 neighbours per entity from step 4 with `{ref, title, kind, edge, dir}` | graph index only, no file reads (the `Retrieval` invariant) | 5–15 ms |

Concrete picks for the experiments (§2.1): embedder **Qwen3-Embedding-0.6B** vs
**granite-embedding-311m-multilingual-r2** vs **bge-m3**; reranker **Qwen3-Reranker-0.6B** vs
**bge-reranker-v2-m3**; runtime sentence-transformers on torch/MPS (already installed through
`anyembed`), GGUF only if it misses the budget. Sparse: none at first; RU stemming via PyStemmer.

Total budget: **≤ 3.5 s p95 with rerank on Metal**, ≤ 400 ms with `rerank=false`; first call pays
model load (embedder + reranker ≈ 1.5–2.5 GB RAM resident at fp16, ~1 GB at Q8 GGUF). Index time:
re-embedding 40k chunks with a 0.3–0.6B model is ~12M tokens — tens of minutes on Metal in the
background warm service (bge-small: minutes); per-write updates stay incremental.

### 3.2 Index changes this implies

- `SCHEMA_VERSION` bump and `BUILT_MARKER` gains the embedder id → one cold rebuild + re-embed.
- `search_chunks` gains `ctx TEXT` (template header), `section TEXT` (outline id), `lang TEXT`;
  FTS5 gains `ctx` and `stems` columns.
- `match.boundary_pattern` / `query._word_pattern`: Unicode letter/digit class instead of `[a-z0-9]`
  (a bug fix that ships regardless of the rest — it affects `find` today).
- `stopwords_ru.txt` beside `stopwords_en.txt`.
- The `name` tier and `find` stay exactly as they are; `recall` adds, it does not replace.

- `chunk.py` cuts on its own `_HEADING_RE`, which does not skip fenced code; `core/vault/sections.py`
  does. Chunk on `sections.outline` instead, so a chunk's `section` is exactly the id `read`
  accepts (heading slug, deduped `-2`; or `lines:A-B` for heading-less bodies). One parse rule.

## 4. The agent-facing shape

### 4.1 Name

`recall` — "recall what the knowledge base says about this". Free in the glossary, the core and
pack ontologies and the eight tool names. Avoided: `search` (kept off MCP on purpose), `ask` (core
kind), `think` (another product's verb), `research`/`question`/`probe`/`signal`/`claim`/`source`
(kinds), `evidence` (a field), `consult` (the bead). Runner-up: `explore`. Docs then write the
metric as "Recall@20" to keep the two apart.

### 4.2 Parameters

| param | type | default | meaning |
|---|---|---|---|
| `question` | string | required | natural language, any language; also the original query (×2 weight) |
| `queries` | list of `{type: lex\|vec\|hyde, text}` | none | caller-written rewrites, 1–6; `lex` → keyword only, `vec`/`hyde` → dense only |
| `intent` | string | none | what the question is for; weighs passage choice and goes to the reranker, never searched alone |
| `type` | string or list | none | kinds to search, as `find` |
| `parent` | ref or name | none | within one container's subtree, as `find` |
| `where` | object | none | field filters with `find`'s operators |
| `limit` | int | 8 | entities returned (passages ≤ 2 each) |
| `rerank` | bool | true | false → ≤ 400 ms, no corrective step |

Not on it: `order`, `facet`, `cursor`, `backlinks_of`, `edge` (structural questions are `find`'s);
`score`, `mode` (the wire has none).

### 4.3 Result

```json
{
  "coverage": "strong",
  "rows": [
    {
      "ref": "project/55", "type": "project", "title": "Household move",
      "summary": "status=active · horizon=bounded",
      "passages": [
        {"section": "movers", "text": "…three quotes from Contoso Movers; the cheapest excludes packing…", "via": ["text", "meaning"]},
        {"section": "lines:40-52", "text": "…", "via": ["graph"]}
      ],
      "related": [
        {"ref": "decision/31", "title": "Pick a mover", "type": "decision", "edge": "decisions", "dir": "out"},
        {"ref": "person/23", "title": "Robin Vale", "type": "person", "edge": "owner", "dir": "out"}
      ]
    }
  ],
  "hint": null
}
```

- **Rows are entities, passages inside.** Keeps a2kay's one-row-per-entity contract and still gives
  the passages and owner the owner asked for. `via` labels how a passage was found (`name`,
  `text` = keyword, `meaning` = dense, `graph`), never a number.
- `related` reuses `read`'s `links` row shape (`{ref, title, edge, dir}`) plus `type`, ≤ 3 per row,
  picked by PPR mass, preferring neighbours that are themselves in the results.
- `coverage` = `strong | partial | weak` from the reranker (§3.1 step 7). `hint` is set on `weak`:
  e.g. "no passage answers this; filters kept: type=decision" or "a name matched: try
  read(ref=…)". This is CRAG's grade, handed to the caller who can act on it.
- Inline items (claims and signals in frontmatter) appear as passages of their owning entity with
  `section` null and their own `ref` in `related` when it has one, as `find` already maps them.

### 4.4 Coexistence with `find` inside the 12 KB budget

- Tool list today: 7,935 B of 12,288 B → **4,353 B headroom**. `find` costs 1,853 B; `recall` with
  the eight parameters above and a ~500-char description is estimated at ~1,300–1,500 B (the
  `queries` array-of-objects schema is the fattest part). Fits with ~2.8 KB left; measure with the
  snapshot method of `test_mcp_tool_list.py` before committing to the number.
- One door per question, not two doors to one question:

| the agent wants | tool |
|---|---|
| an entity by id, name, alias, date, phrase | `find(text=…)` |
| entities filtered, ordered, counted, by link | `find(…)` |
| "what do we know about X", "why did we decide Y", a paraphrase, another language | `recall(question=…)` |
| the full section behind a passage | `read(ref, section)` |

- `find`'s `related` tier: keep it until E8 shows `recall` answers the "nothing matched" case; then
  `find` can end its empty result with "no entity holds every word; ask recall(question=…)" instead
  of a weak semantic tail (open decision D5).
- Descriptions cross-reference each other in one line each; the `intro` routes table gains two
  `recall` rows, which `test_intro_routes.py` runs.

### 4.5 Relation to `consult` (a2kay-3km)

- `recall` is the deterministic, model-light retrieval primitive in the engine; `consult` is the
  budgeted step that calls `recall` (several times, with its own rewrites), then a stronger model
  that synthesises an answer with refs, conflicts and gaps.
- The pieces of CRAG/Self-RAG that need a generative model (LLM relevance grading, corpus-steered
  expansion, decomposition) live in `consult`, not `recall`.
- A cheap host model without `consult` gets typed sub-queries and `coverage` to steer by itself.

## 5. Evaluation plan

### 5.1 Fixture

- `tests/coldvault` cannot measure meaning: `filler.py` writes seeded random `WORDS`, "no faker",
  by design. A new fixture `tests/recallbench/`:
  - ~400 entities over the kernel kinds (project, call, decision, claim, signal, source, artifact,
    person, company, question), **fictional only** (Robin Vale, Acme, Fabrikam, Contoso, Zephyr …),
    prose written once with an LLM and committed (deterministic thereafter);
  - languages: ~50 % EN, ~35 % RU, ~15 % mixed (RU body with EN terms, EN body quoting RU);
  - real link structure: decisions `based_on` claims, calls citing people, projects containing
    research — so graph questions have graph answers;
  - distractors: near-duplicate entities, same words in another sense, stale superseded claims.
- ~200 questions in 8 classes, ~25 each: exact id/name · keyword · paraphrase (no shared words) ·
  **cross-lingual RU→EN and EN→RU** · inflected Russian · multi-hop via links ("what did the person
  who owns X decide about Y") · aggregate within a container · **unanswerable** (KB does not hold it).
- Qrels: graded 0–3 per (question, entity) **and** per (question, section); YAML beside the fixture.
  Labelled by an LLM judge with an UMBRELA-style prompt ([UMBRELA](https://arxiv.org/abs/2406.06519),
  [LLM relevance labelling](https://arxiv.org/abs/2309.10621)), then 20 % spot-checked by the owner;
  agreement (Cohen κ) reported. Known weakness: judges separate top systems poorly
  ([critique](https://arxiv.org/abs/2412.17156)) — owner spot-checks decide close calls.
- A private set of the owner's own questions over the real vault, run read-only, never committed
  (AGENTS.md: no real data in the repo), as a sanity check of the fictional numbers.

### 5.2 Metrics

| metric | level | why |
|---|---|---|
| nDCG@10 | entity and section | ranking quality of what the agent reads |
| Recall@20 | entity and section | did the answer reach the reranker / the agent at all |
| MRR@10 | entity | known-item and exact classes |
| abstain accuracy | question | `coverage=weak` on unanswerable, not on answerable |
| latency p50/p95, RAM | per stage | the budget in §3.1 |
| tool-list bytes | — | the 12 KB contract |

Tooling: [ranx](https://pypi.org/project/ranx) (metrics, paired randomization tests, fusion
optimisation). A `a2kay admin bench recall` command prints the table per class, the way `qmd bench`
does.

### 5.3 Agentic eval

- Tasks: 40 questions from the fixture, each with gold facts and gold refs.
- Runs: a cheap host model and a strong one, each with (a) today's eight tools, (b) + `recall`.
- Measured: answer correctness (LLM judge against gold facts), cited refs ⊂ gold refs, tool calls,
  tokens read, wall time. `recall` earns its place only if (b) beats (a) on correctness at equal
  or fewer tokens — retriever quality matters under agents ([BrowseComp-Plus](https://arxiv.org/abs/2508.06600)),
  but a strong agent with BM25 can close much of the gap ([Pi-Serini](https://arxiv.org/abs/2605.10848)).

### 5.4 Experiment order — each stage must earn its place

Gate for every step: **+2 points nDCG@10 overall** (paired randomization test p < 0.05), **no class
down by more than 1 point** (exact/name classes must not move), latency inside its §3.1 line.

| # | experiment | compared against | adopt if |
|---|---|---|---|
| E0 | baseline: today's `find(text)` tiers and today's `related` path, run as passages | — | numbers recorded |
| E1 | RU snowball column, ё→е, Unicode boundaries, RU stopwords | E0 | RU and inflected classes up; the boundary fix ships anyway |
| E2 | multilingual embedder: 2–3 candidates from §2.1 | E1 | best overall; EN classes not below bge-small |
| E3 | template context header on chunks (dense + `ctx` column); chunk size 1,100 vs 2,000 vs whole section | E2 | gate |
| E4 | reranker top 40; pure rerank vs qmd blend; 2 candidate models | E3 | gate + p95 ≤ 3.5 s Metal |
| E5 | caller sub-queries + `intent` (agentic eval, and replayed fixed rewrites) | E4 | correctness up in §5.3 |
| E6 | graph leg: entity linking + PPR, weight 0.25 / 0.5 / 1.0 | E4/E5 | multi-hop up, single-hop not down |
| E7 | learned sparse leg (opensearch multilingual doc-only), beside or instead of the RU stem column | best so far | gate; else drop |
| E8 | corrective widening + `coverage`; τ calibrated | best so far | abstain accuracy up, Recall@20 up on weak queries |
| E9 | RRF vs convex combination (tuned α); top-rank bonus | best so far | gate |
| E10 | LLM-written chunk context as a budgeted pack job | best so far | gate, and cost per 1k chunks stated |

## 6. Open decisions for the owner

| # | decision | options | recommendation | why |
|---|---|---|---|---|
| D1 | Does a local generative model (qmd's 1.7B expander) count as a "model call" under ADR 0042 §5? | (a) yes — rewriting by the caller and `consult` only; (b) no — ship a local expander in the engine | **(a)** for v1 | the caller is an LLM with the conversation's context; server-side expansion hurts strong retrievers on unknown topics; qmd's own MCP path already relies on caller rewrites. Revisit only if E5 shows cheap host models fail to write sub-queries |
| D2 | Is a cross-encoder reranker "the engine stays model-free"-compatible? | (a) yes, non-generative scoring like the embedder; (b) no | **(a)** | same class of model as the embedder already in the engine; no text generated, no API, no cost cap needed |
| D3 | New tool vs `find` growing a `question` mode | (a) `recall` tool; (b) `find(question=…)` | **(a)** | different result unit (passages + neighbours) and different matching contract (no every-word rule, no exact `total`); a mode flag on `find` would make one tool with two contracts — the thing mcp-wire-v2 removed |
| D4 | Row grouping | (a) entity rows with ≤ 2 passages; (b) flat passage rows each carrying its entity | **(a)** | keeps one-row-per-entity; agent sees entity, kind, neighbours once; (b) repeats them |
| D5 | `find`'s `related` tier after `recall` exists | keep / drop and point to `recall` | **decide after E8** | drop only if `recall` answers the "no text match" class at least as well |
| D6 | Embedder license | Apache/MIT only, or accept model-specific terms (e.g. Gemma terms) | **Apache/MIT only** unless a gated model wins E2 by a clear margin | a2kay is public and installable by others |
| D7 | Vector storage at larger dims | sqlite-vec scalar scan; in-memory fp16 numpy matrix; `vec0` ANN; Matryoshka 512-d | **numpy matrix, Matryoshka if E2 shows ≤ 0.5 point loss** | 40k × 1024 scalar scan ≈ 180 ms; the matrix is ~10 ms and 80 MB; ANN not needed at this size |
| D8 | Runtime for the models | torch + transformers (already deps via `anyembed`), llama-cpp-python GGUF on Metal, onnxruntime | **torch/MPS first** (no new heavy dep); GGUF if RAM or latency misses the budget | `anyembed` is the shelf seam; a reranker seam belongs beside it (`anyrerank` candidate, promote on second consumer) |
| D9 | Latency stance | `rerank=true` default (~1–3 s) vs off by default | **on by default** | the owner prefers quality; `rerank=false` stays for loops |
| D10 | Bench fixture authorship | LLM-written fictional prose committed once vs hand-written | **LLM-written, owner-reviewed sample** | 400 entities by hand is weeks; review catches real-data leaks (AGENTS.md hard gate) |
| D11 | Passage label vocabulary | `via: name\|text\|meaning\|graph` vs reuse `find`'s `match` words (`name\|text\|related`) plus `graph` | **reuse `related`** for the dense label | one vocabulary across both tools; the glossary's rule of use and `test_mcp_vocabulary.py` would force the choice anyway; the §4.3 example's `meaning` becomes `related` |

## Sources

qmd
- Repository and README: https://github.com/tobi/qmd
- Release notes (v2.1.0, v2.5.x, v2.8.3): https://github.com/tobi/qmd/releases ; CHANGELOG: https://github.com/tobi/qmd/blob/main/CHANGELOG.md
- Pipeline code read: `src/store.ts`, `src/llm.ts`, `src/db.ts`, `src/mcp/server.ts` at main (2026-10-05)

Techniques
- Contextual Retrieval: https://www.anthropic.com/news/contextual-retrieval
- Reconstructing Context (contextual vs late chunking): https://arxiv.org/abs/2504.19754
- ConTEB (context outside the chunk): https://arxiv.org/abs/2505.24782
- dsRAG contextual chunk headers: https://pypi.org/project/dsrag
- Late Chunking: https://arxiv.org/abs/2409.04701
- HyDE: https://arxiv.org/abs/2212.10496
- query2doc: https://arxiv.org/abs/2303.07678
- When do generative query and document expansions fail: https://arxiv.org/abs/2309.08541
- LLM-based query expansion fails for unfamiliar and ambiguous queries: https://arxiv.org/abs/2505.12694
- Corpus-Steered Query Expansion: https://arxiv.org/abs/2402.18031
- RAG-Fusion: https://arxiv.org/abs/2402.03367
- Step-Back Prompting: https://arxiv.org/abs/2310.06117
- CRAG: https://arxiv.org/abs/2401.15884
- Self-RAG: https://arxiv.org/abs/2310.11511
- GraphRAG: https://arxiv.org/abs/2404.16130
- LightRAG: https://arxiv.org/abs/2410.05779
- HippoRAG 2: https://arxiv.org/abs/2502.14802
- RAPTOR: https://arxiv.org/abs/2401.18059
- RAG vs GraphRAG, a systematic evaluation: https://arxiv.org/abs/2502.11371
- GraphRAG-Bench: https://arxiv.org/abs/2506.05690
- Unbiased GraphRAG re-evaluation: https://arxiv.org/abs/2506.06331
- Reranker BEIR table: https://www.elastic.co/search-labs/blog/elastic-semantic-reranker-part-2
- RankGPT: https://arxiv.org/abs/2304.09542
- BRIGHT: https://arxiv.org/abs/2407.12883 ; Rank1: https://arxiv.org/abs/2502.18418 ; ReasonIR: https://arxiv.org/abs/2504.20595
- RRF: https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf
- Fusion functions for hybrid retrieval: https://arxiv.org/abs/2210.11934
- Search-R1: https://arxiv.org/abs/2503.09516 ; ReSearch: https://arxiv.org/abs/2503.19470
- BrowseComp-Plus: https://arxiv.org/abs/2508.06600
- Pi-Serini (tuned BM25 under agents): https://arxiv.org/abs/2605.10848
- Writing tools for agents: https://www.anthropic.com/engineering/writing-tools-for-agents
- Dense X Retrieval (propositions): https://arxiv.org/abs/2312.06648
- Chunk size study: https://arxiv.org/abs/2505.21700

Models and runtimes
- Qwen3-Embedding-0.6B: https://huggingface.co/Qwen/Qwen3-Embedding-0.6B ; GGUF: https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF ; 4B/8B table: https://huggingface.co/Qwen/Qwen3-Embedding-8B
- granite-embedding r2: https://huggingface.co/ibm-granite/granite-embedding-311m-multilingual-r2 ; table: https://huggingface.co/blog/ibm-granite/granite-embedding-multilingual-r2
- bge-m3: https://huggingface.co/BAAI/bge-m3 ; paper: https://arxiv.org/abs/2402.03216
- embeddinggemma-300m: https://huggingface.co/google/embeddinggemma-300m
- harrier-oss-v1-270m: https://huggingface.co/microsoft/harrier-oss-v1-270m
- multilingual-e5: https://huggingface.co/intfloat/multilingual-e5-large-instruct ; report: https://arxiv.org/abs/2402.05672
- gte-multilingual-base: https://huggingface.co/Alibaba-NLP/gte-multilingual-base
- jina-embeddings-v3 license: https://huggingface.co/jinaai/jina-embeddings-v3 ; v5: https://jina.ai/news/jina-embeddings-v5-text-distilling-4b-quality-into-sub-1b-multilingual-embeddings
- Qwen3-Reranker-0.6B: https://huggingface.co/Qwen/Qwen3-Reranker-0.6B ; CrossEncoder conversion: https://huggingface.co/tomaarsen/Qwen3-Reranker-0.6B-seq-cls ; GGUF: https://huggingface.co/ggml-org/Qwen3-Reranker-0.6B-Q8_0-GGUF
- bge-reranker-v2-m3: https://huggingface.co/BAAI/bge-reranker-v2-m3
- Multilingual reranker comparison table: https://huggingface.co/jinaai/jina-reranker-v3
- gte-multilingual-reranker-base: https://huggingface.co/Alibaba-NLP/gte-multilingual-reranker-base
- mxbai-rerank-base-v2: https://huggingface.co/mixedbread-ai/mxbai-rerank-base-v2
- ms-marco-MiniLM-L6-v2: https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2
- opensearch multilingual sparse: https://huggingface.co/opensearch-project/opensearch-neural-sparse-encoding-multilingual-v1
- splade-v3: https://huggingface.co/naver/splade-v3
- fastembed supported models: https://qdrant.github.io/fastembed/examples/Supported_Models/
- MLX throughput, Qwen3-Embedding: https://github.com/jakedahn/qwen3-embeddings-mlx ; https://omlx.ai/benchmarks/eb3gut7d
- SQLite FTS5: https://www.sqlite.org/fts5.html ; PyStemmer: https://pypi.org/project/PyStemmer/ ; Snowball: https://snowballstem.org/algorithms/ ; fts5-snowball: https://github.com/abiliojr/fts5-snowball ; APSW text search: https://rogerbinns.github.io/apsw/textsearch.html
- llama-cpp-python: https://github.com/abetlen/llama-cpp-python

Evaluation
- ranx: https://pypi.org/project/ranx ; ir-measures: https://arxiv.org/abs/2111.13466
- UMBRELA: https://arxiv.org/abs/2406.06519
- LLMs can predict searcher preferences: https://arxiv.org/abs/2309.10621
- Limits of LLM relevance judgments: https://arxiv.org/abs/2412.17156
