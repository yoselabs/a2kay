# Chunking: a2kay vs qmd, and what fits an entity graph

Status: research, 2026-10-06. Nothing built. Builds on `retrieval-beyond-qmd.md` (pipeline, eval plan)
and `embedder-speed-quality.md` (embedder speed). No model was loaded and no GPU was used: every
number below is a CPU-only re-chunk of the real vault (read-only) or a read-only query of the two
indexes. Scripts: scratchpad `chunking/{measure_index,sim,validate,variants}.py`.

Verdict:

- The 4.4x chunk-count gap with the owner's qmd index (124,285 vs 28,493) has two causes. **1.7x is
  corpus difference**: qmd's index stopped on 2026-08-01, and today's vault holds ≥ 35.9M chars in
  files created after that (almost all lifted `.md` notes, not attachment projections qmd cannot see). **2.5x is chunking**: on today's vault, qmd's algorithm makes 48,953 chunks.
- **Tokens, not chunks, are the same.** On today's vault, a2kay embeds 31.3M bge-m3 tokens and qmd's
  algorithm would embed 32.5M. So chunking does not explain an indexing-time gap, except for the
  per-chunk call overhead, which nobody has measured yet.
- **Bug-class finding:** the shipped embedder truncates at 512 tokens (`anyembed` default, never
  overridden). 2,343 of today's chunks (1.9%, a slight undercount) lose their tails, 85% of them
  markdown tables in artifacts. The reranker also truncates at 512. Any larger-chunk experiment must
  raise both limits first.
- Chunking quality problems a2kay actually has: 12.1% of body chunks are under 200 chars (one-line
  heading sections), plus 7.4k identity rows. 57.6% of window cuts fall inside a word (letter or
  digit on both sides), because windows are cut at a fixed character offset.
- Best fit, ranked: (1) structure-aware packing of small sections, with qmd-style break scoring
  inside long ones; (2) entity-aware rows (a field row and a link-neighbourhood row per entity);
  (3) a bigger-chunk / small-to-big test for artifacts and calls. LLM-written context, propositions,
  semantic chunking and multi-vector are not worth it here (§4).
- **Eval blind spot:** `tests/retrieval_eval` anchors are at most 355 chars of body (98 anchors,
  773 chunks for 378 entities). It cannot measure anything about how long documents are chunked,
  yet artifacts and calls are 79% of chunks.

---

## 1. qmd's chunking, exactly

Read from the upstream repository at main `93d211f` (2026-10-06, package.json 2.8.3). The chunking
functions `chunkDocumentWithBreakPoints` and `BREAK_PATTERNS` are md5-identical to tag `v2.8.3`.
The token chunker differs only by threading the `llm` parameter. The scratchpad copies
(`qmd_store.ts`) are an older snapshot of the same code. Permalinks below use
`https://github.com/tobi/qmd/blob/93d211f9ef4a869a9aed0d075ca767dda552627f/src/…`.

| step | what it does | source |
|---|---|---|
| input | the **raw file**, frontmatter included. `insertContent(db, hash, content)` stores the file as read, and the embed loop chunks `doc.body` = that content. The CHANGELOG [Unreleased] entry says "Frontmatter stays ordinary searchable content — no chunking, embedding … changes" | `store.ts#L2040`, `#L2454-L2465`, CHANGELOG |
| target size | `CHUNK_SIZE_TOKENS = 900`, overlap `floor(900 × 0.15) = 135` tokens, break-search window 200 tokens | `store.ts#L166-L173` |
| char pass (the embed path) | `chunkDocumentByTokensWithLlm` converts at `avgCharsPerToken = 3`, which gives **2,700 / 405 / 600 chars** (max / overlap / window). The 3,600 / 540 / 800 constants belong to the sync `chunkDocument` (tests and legacy only). **Correction:** `retrieval-beyond-qmd.md` §1.1 says "≈3,600 chars" | `store.ts#L3840-L3858`, `#L169-L173` |
| short-doc path | `content.length <= maxChars` gives one chunk, the whole file | `store.ts#L426-L428` |
| break points | regex, each matched on the `\n` that precedes the element: h1 100, h2 90, h3 80, h4 70, h5 60, h6 50, code fence 80, hr (`---`/`***`/`___` line) 60, blank line 20, list item 5, numbered item 5, newline 1. Where several patterns hit one position, the highest score wins | `store.ts#L222-L262` |
| cut choice | within `[target − window, target]`, pick the break with the highest `score × (1 − (d/window)² × 0.7)`. A break inside a fenced block is skipped. If there is no break, cut at the target | `store.ts#L313-L349`, fences `#L269-L298` |
| advance | next start = `end − overlap`. If that does not move forward, start = `end`. Surrogate pairs are never split | `store.ts#L418-L474` |
| token check | tokenize each chunk with the embedding model. If it is > 900 tokens, re-chunk it at `floor(900 × chars/token × 0.95)`, with overlap and window halved, recursively. Halve again if there is no progress; truncate by tokens as the last resort | `store.ts#L3862-L3934` |
| code | tree-sitter break points merge in only with `--chunk-strategy auto`; the CLI default is `regex`; `.md` is never AST-chunked | `store.ts#L3758-L3780`, `cli/qmd.ts#L3386`, `ast.ts#L52` |
| context prepended | embeddinggemma: `title: {title} \| text: {chunk}`; Qwen3-Embedding: `{title}\n{chunk}`. Title = the first `#`/`##` heading anywhere in the file, else the filename stem. No kind, no heading path, no parent | `llm.ts#L112-L119`, `store.ts#L3490-L3519` |
| quirks | `\n#tag` at the start of a line scores as an h1 (100). The frontmatter's closing `---` is an hr break (60). YAML is embedded verbatim in the first chunk | `store.ts#L222-L235` |

**Re-implementation validated against the real qmd index.** I ported the algorithm to Python and ran it
over the 5,513 active contents in the owner's qmd index (copy at scratchpad `index.sqlite`). It gives
28,116 chunks vs 28,493 real (−1.3%), with 87.5% of documents exact. The residue comes from the
tokenizer: the port re-splits with bge-m3's XLM-R tokenizer, while qmd uses embeddinggemma's (that
one is not in the local cache). Without the token re-split the port gives 25,523, so the >900-token
re-split adds about 10% of qmd's chunks.

## 2. a2kay today, measured

Code (HEAD `208a5ca`):

- `chunk.py#L20-L22`: split on `^#{1,6}\s`. This regex does not skip fenced code; `core/vault/sections.py`
  does. Each section is then windowed separately at `CHUNK_CHARS = 1100`, overlap 150.
- `chunk.py#L54-L56`: a window ends at a fixed offset (`segment[start:end]`), with no break search.
- `index.py#L446-L482`: per file, the body chunks, then one row per inline item, then one **identity
  row** (title + aliases) (`#L752-L777`).
- `index.py#L784-L791`: what gets embedded is `kind · title · parent title · heading path` + `\n` +
  body (`fuzzy.py#L50` `ctx_prefix=True`). The header is not stored in `body`. FTS indexes body only.
- Embedder: `embed.py` uses `anyembed.LlamaCppEmbedder(...)` with no `max_tokens` argument, so the
  default 512 applies, with `n_ctx = n_batch = n_ubatch = 512`. A longer text keeps its first 510
  tokens (`anyembed/llamacpp.py#L59`, `#L117-L126`, `#L142-L147`). Reranker: `rerank.py#L44`
  `max_tokens = 512`.

### 2.1 Live index (`~/.config/a2kay/default/search.sqlite`, read-only; build in progress, 52.5k of 124k embedded)

| | chunks | chars | p10 | p50 | p90 | max | < 200 chars |
|---|---:|---:|---:|---:|---:|---:|---:|
| all rows | 124,285 | 89.1M | 82 | 865 | 1,100 | 1,100 | 17.1% |
| body chunks (re-chunked, matches the index to the row: 116,858 + 7,427 identity/inline = 124,285) | 116,858 | 88.6M | 167 | 964 | 1,100 | 1,100 | 12.1% |

- Tiny body chunks (14,102): 12,572 are **whole sections under 200 chars** (a heading with one line
  under it), and 1,530 are tail windows. Tail windows are ≥ 150 chars by construction, because each
  repeats the previous window's last 150 chars.
- Identity rows (~7.4k) are all short by design. `source` has no body at all: 100% of its chunks are
  tiny, max 190.
- Overlap: 88.6M chunk chars for 80.6M body chars, so 10% is duplicated.
- Window cuts inside a word: 31,123 of 54,069 non-final windows (57.6%; the characters on both
  sides of the cut are letters or digits, measured on the unstripped text).
- Tokens (bge-m3): 26.3M body, **31.3M embedded with headers** (the header adds 18M chars, +19%).
  Per chunk: p50 292, p90 422, max 1,150. **2,343 embedded texts are > 512 tokens and get truncated.**
  Of the body chunks over ~470 tokens (1,866), 85% are markdown tables and 13% are code or symbol-dense
  text; 93% are artifacts. Header figures leave out the parent title (the re-chunk did not join it),
  so the header chars, token totals and truncated count are slight undercounts.

By type (chunks / chars / p50 chars / tiny share / files / chunks per file p50–p90–max):

| type | chunks | chars | p50 | tiny | files | per file p50 / p90 / max |
|---|---:|---:|---:|---:|---:|---|
| artifact | 83,135 | 60.8M | 876 | 14.6% | 3,222 | 16 / 50 / 1,027 |
| call | 15,034 | 14.9M | 1,100 | 5.1% | 587 | 24 / 48 / 133 |
| signal | 8,723 | 5.0M | 516 | 30.9% | 1,326 | 5 / 12 / 67 |
| research | 4,938 | 2.8M | 495 | 24.1% | 177 | 20 / 55 / 205 |
| capture | 3,017 | 1.5M | 397 | 28.2% | 385 | 5 / 15 / 78 |
| claim | 2,376 | 0.95M | 234 | 45.7% | 688 | 3 / 5 / 14 |
| decision | 2,020 | 0.94M | 405 | 27.1% | 293 | 6 / 10 / 21 |
| project | 1,789 | 0.81M | 362 | 33.1% | 107 | 13 / 27 / 165 |
| other 10 kinds | 3,253 | 1.6M | — | 15–100% | 603 | — |

(Chunks per file count identity and inline rows; the tiny shares include identity rows.)

### 2.2 The qmd index of the same vault (owner's, copy, read-only)

| | value |
|---|---|
| last write | documents `modified_at` max 2026-08-01, vectors `embedded_at` max 2026-08-01 (the file mtime of Oct 1 is not a re-index) |
| documents | 6,637 active (+51 inactive); 5,513 unique active contents; 51.0M chars |
| chunks | **28,493 for active contents**. The 31,382 rows in `content_vectors` include 2,889 orphaned vectors of 1,101 stale hashes |
| chars / chunk | 1,790 (no overlap counted) |
| scope | pre-migration layout: `Skills/` 10.9M chars (a2kay excludes it), `Projects/` 12.7M (a2kay today: 41.8M), `Researches/` 14.4M (30.2M), `Calls/` 14.8M (14.9M, unchanged) |

### 2.3 Where the gaps come from

| step | chunks | chars embedded | bge-m3 tokens | note |
|---|---:|---:|---:|---|
| qmd, real, vault as of 2026-08-01 | 28,493 | 51.0M + overlap | — | ground truth |
| qmd algorithm, **today's vault** (port, raw files, title prefix) | 48,953 | 108.4M | 32.5M | ×1.72 = corpus difference (mostly growth) |
| a2kay, today's vault | 124,285 | 106.5M (body 88.6M + headers 18M) | 31.3M | ×2.54 = chunking |

- **Chars (51M vs 89M): a different corpus, mostly growth.**
  - qmd's 51.0M includes 10.9M of `Skills/` plus small folders a2kay does not index, so it is ≈ 40M
    comparable.
  - In today's vault, files with `created ≤ 2026-08-01` hold 53.0M raw chars (≈ 48M after subtracting
    their share of the lift's frontmatter). The ~8M residual is unexplained. A likely cause:
    `created` is the earlier of the K add commit and K's own date (`98d34af`), so content added to K
    after Aug 1 can carry an older date. That also makes the 35.9M in 1,980 files with
    `created > 2026-08-01` a lower bound.
  - Projections are not the cause. Of the artifact bodies, 45.6M chars come from `k_source: *.md`
    notes, 7.3M from extension-less sources and 1.4M from `.vtt` transcripts; PDF-sourced artifacts
    hold 0.1M (many have a pending `projection_status`).
  - `body` does **not** contain the context header. That header is added only at embed time.
- **What qmd embeds that a2kay does not:** 8.4M chars of YAML frontmatter (9.4% of raw), plus 15%
  overlap (17M chars of duplication on today's vault).
- **What a2kay embeds that qmd does not:** 18M chars of context headers, 7.4k identity rows, and 10%
  overlap.
- **Chunk shape:** qmd p10 / p50 / p90 = 1,113 / 2,396 / 2,685 chars, 0% tiny, tokens p50 695.
  a2kay: 167 / 964 / 1,100, 12.1% tiny, tokens p50 292. Under a2kay's 512-token embedder, **84% of
  qmd-shaped chunks would be truncated** (41,269 of 48,953 are > 512 tokens).

### 2.4 What this means for embedding time

- Embedding time follows tokens. Total tokens are equal within 4% (31.3M vs 32.5M), so a2kay's
  2.5x chunk count does not make it 2.5x slower. bge-m3 GGUF ran at 25.0 chunks/s × 346
  tokens ≈ 8.6k tokens/s (`embedder-speed-quality.md`). 31.3M tokens is then about **60 min**, more
  than the doc's 48–52 min, because that estimate counted body chars only, without the +19% header.
  This is an estimate.
- What is left over is the **per-chunk cost**: llama.cpp runs one sequence per decode
  (`anyembed/llamacpp.py#L117`). a2kay makes 124k decode calls where qmd's algorithm would make 49k.
  The fixed cost per call has not been measured. The test, after the build finishes: time 512 chunks
  of ~30 tokens against 512 of ~346. Attention is a small share at these lengths (≈ L/6d ≈ 5–11% of
  FLOPs for d = 1024), so longer chunks are not much more expensive per token.
- The qmd-vs-a2kay speed gap is still mostly the **model** (embeddinggemma about 2x faster on
  llama.cpp, per the prior doc) and the **corpus**: qmd last indexed 57% of today's chars.

## 3. Side by side

| dimension | a2kay | qmd |
|---|---|---|
| unit fed to the chunker | entity body, frontmatter stripped | raw file including YAML |
| primary split | every ATX heading starts a new segment (not fence-aware) | none; headings are only high-scored break candidates, so small sections pack together |
| size | 1,100 chars (≈ 290 bge-m3 tokens p50) | 2,700 chars in the first pass, ≤ 900 model tokens hard |
| overlap | 150 chars (14%), per section | 405 chars (15%), across the doc |
| cut point | fixed char offset, inside a word at 57.6% of cuts | best-scored break within 600 chars back, squared-distance decay, never inside a fence |
| short docs | each section separately, so many tiny chunks | the whole doc is one chunk if ≤ 2,700 chars |
| tiny chunks (< 200) | 12.1% of body chunks + 7.4k identity rows | ~0% |
| token limit | none at chunk time; the embedder silently truncates at 512 (1.9% of chunks) | tokenizer re-split to ≤ 900 (≈10% extra chunks) |
| context in the embedded text | `kind · title · parent title · heading path` (per chunk, exact) | `title: {first H1/H2 or filename}` |
| context in BM25 | none (body only; the context column is planned, retrieval-beyond §3.2) | FTS is document-level: filepath ×1.5, title ×4, body ×1 |
| structure beyond text | identity row (title + aliases), one row per inline item with its own `node_uri`; `section` id per chunk (opens via `read`) | none; `pos` per chunk |
| frontmatter fields | not embedded (filters in `find` instead) | embedded as raw YAML text |
| code | heading regex can split inside fences | fence-aware; tree-sitter opt-in |
| chunks, today's vault | 124,285 | 48,953 (port) |
| tokens embedded, today's vault | 31.3M | 32.5M |

## 4. Methodologies for this system

Our case: an entity graph. Typed frontmatter, bodies with headings, typed links, containment. 79% of
chunks come from long artifact and call bodies (lifted notes, PDFs, transcripts), and 21% from short
entities. "Cost" assumes 85M chars ≈ 26M body tokens and bge-m3 GGUF at ≈ 8.6k tokens/s.

| method | evidence (primary) | verdict for our case | index cost on our vault | expected gain here | what our eval can measure |
|---|---|---|---|---|---|
| **Structure-aware heading chunking (current)** | Element-type chunking (titles start a chunk, short elements merged up to a target size): best FinanceBench retrieval and QA, with half the chunks of the aggregate baseline (62,529 vs 112,155) ([Jimeno Yepes 2024](https://arxiv.org/abs/2402.05131), Tables 3–5). Note it **merges** short elements; a2kay does not | **supported**, but our version has two defects: no merging (12% tiny) and fixed-offset cuts | baseline | — | short-entity classes only |
| Fixed-size with overlap | Fixed-size matched or beat semantic chunkers on real (non-stitched) documents ([Qu 2024](https://arxiv.org/abs/2410.13070), Tables 1–2). Overlap: no clear gain ([Late Chunking A.2, Table 6](https://arxiv.org/abs/2409.04701)); no-overlap improves token efficiency ([Chroma 2024](https://www.trychroma.com/research/evaluating-chunking), vendor report) | **supported** as a strong baseline. Our 150-char overlap costs 10% of tokens for an unproven gain | overlap 0 saves ~10% tokens (~6 min) | ±0 quality expected | no (needs long docs) |
| qmd scored break points | No published evaluation (qmd ships `qmd bench`, no numbers); hand-set weights | **untested**; the mechanism fixes our mid-word cuts at zero cost | ±0 (same tokens; `split_bp1100` variant: 120,952 chunks) | small; cleaner passages for the reranker and snippets | no |
| Pack small sections (structure-aware + merge) | Same source as row 1 (merge-to-target). Chroma: 200–400-token chunks score best on recall/IoU (vendor) | **supported in principle, untested here** | `pack1100`: 103,828 chunks (−11%), tiny 12.1% → 2.7%, tokens +0.6% | fewer junk vectors in the dense top-k; a heading-only chunk no longer matches on its title words alone | partly: fixture entities are short, so a merge changes their 1–3 chunks |
| Semantic chunking (embedding-similarity boundaries) | Qu 2024: gains only on artificially stitched documents; "fixed-size chunking often performed better" on real ones; "costs … not justified". Chroma: ClusterSemantic 200 tok best by a little (vendor, one embedder) | **refuted** for us: our documents already have heading structure; we would pay for one extra embedding pass | +1 embedding pass over ~850k sentences (≈ +50 min of tokens, plus per-call overhead) | ≈ 0 | no |
| Late chunking | BEIR (4 datasets, 3 models): avg nDCG@10 52.2 → 54.0 with fixed boundaries; best at small chunks; **loses on needle-type tasks** with large chunks ([Günther 2024](https://arxiv.org/abs/2409.04701), Table 2, §4.2). Tested only with mean-pooling models. ConTEB: off-the-shelf embedders do not use document context; late chunking helps more after contrastive post-training ([Conti 2025](https://arxiv.org/abs/2505.24782)). Contextual retrieval keeps relevance better; late chunking is cheaper ([Reconstructing Context 2025](https://arxiv.org/abs/2504.19754), abstract only) | **untested for us, and unlikely to fit**: bge-m3 is **CLS-pooled** (`embed.py`), unlike the mean-pooling models tested. Artifacts run past 8k tokens (p90 50 chunks ≈ 15k tokens). It would need `n_ctx` 8192 and a custom pooling path outside `anyembed` | same tokens, but 8k-token sequences (attention ≈ L/6d ≈ +130% FLOPs at 8k) | small; our template header already supplies most of the document context | no |
| Template context header (current, `ctx_prefix`) | ladder `E4-m3` → `E4-m3-ctx`: overall nDCG@10 0.868 → 0.881, Recall@20 0.922 → 0.948, recency +11 points, fuzzy_decision +2.8 (scratchpad `ladder/`; 108 queries, 1 query ≈ 1 point) | **supported (small eval)** | +19% tokens (already paid) | in place | yes (done) |
| Anthropic contextual retrieval (LLM-written context per chunk) | top-20 failure rate 5.7% → 3.7% (−35%) dense; → 2.9% with contextual BM25; → 1.9% with a reranker; $1.02 per M doc tokens with prompt caching, assuming 800-token chunks of 8k-token docs ([Anthropic 2024](https://www.anthropic.com/news/contextual-retrieval), vendor's own benchmark) | **untested**; most of its gain is "what document is this from", which our exact header already says. It also breaks "engine model-free" (ADR 0042 §5) unless run as a budgeted pack job | 117k LLM calls, ~9M output tokens. At API prices, roughly $27–80 (our chunks are 3.5x smaller than their assumption, so more calls per doc token); on a local 27B model, days (estimate) | unknown beyond the header; the most likely place is artifacts whose sections lack a heading | E10 in retrieval-beyond §5.4, only on the private real-vault set |
| Parent-child / small-to-big (match small, return the section) | No paper-grade primary source found (framework docs only). Indirect: Jimeno Yepes 2024, page vs paragraph accuracy, shows match unit ≠ return unit | **untested**; design already planned (retrieval-beyond §3.1 step 8, `read(ref, section)`) | ~0 (the `section` id is stored per chunk) | the reranker and agent read a coherent section, not a 1,100-char fragment | yes, at section level once qrels have section grades |
| Proposition chunking | Recall@20 +10.1 with unsupervised retrievers, only +2.7 with supervised ones ([Chen 2023, Dense X](https://arxiv.org/abs/2312.06648)) | **refuted for us**: bge-m3 is supervised (gain shrinks to ~+2.7), and `claim`/`signal` kinds plus inline items already are authored propositions | an LLM rewrite of 85M chars: days locally, or ~$100s through an API (estimate) | small | no |
| Entity-aware rows (field row, link-neighbourhood row) | No external primary source. Internal: identity rows + `ctx` header already help (row above); the graph leg carries multi-hop (retrieval-beyond §2, HippoRAG 2) | **untested; best structural fit**: the fixture's weak classes are entity-level (recency 0.567, multihop 0.839) | +7.4k short rows per row type (+6% chunks, < +1% tokens) | recency / status / owner questions ("blocked decisions Robin owns") that body text never states | **yes** (the fixture is entity-centric) |
| Multi-vector (bge-m3 ColBERT) / sparse heads | MLDR nDCG@10: dense 52.5, multi-vec 57.6, sparse 62.2, dense+sparse 64.8 ([BGE-M3](https://arxiv.org/abs/2402.03216), Table 3); on MIRACL-ru, sparse adds nothing over dense (retrieval-beyond §2.1) | ColBERT: **refuted on cost**: 26M tokens × 1024-d × 2 B ≈ **53 GB**. Sparse: **untested**; the GGUF/llama.cpp path exposes only CLS pooling, so the sparse head needs the torch model | ColBERT 53 GB; sparse one extra torch pass (~50–60 min) | sparse helps long docs (MLDR) = our artifacts | no (needs long docs) |
| Bigger chunks for artifacts/calls (1,100 → 2,000 chars) | 64–128 tokens best for short factoid answers, 512–1024 for answers that need context; depends on the embedder ([chunk-size study 2025](https://arxiv.org/abs/2505.21700), abstract only) | **untested**; needs `max_tokens` ≥ 1024 on the embedder and the reranker first | `pack2000`: 56,969 chunks (−51%), tokens −4%; 19,652 chunks > 512 tokens | fewer, more coherent passages for transcripts; risk on needle facts | no (needs long docs) |

## 5. Recommendation: spikes, ranked

Prerequisite (a fix, not a spike): **stop silently truncating.** The embedder truncates at 512 tokens;
today's longest embedded chunk is 1,150. Options:

- Raise `max_tokens` to ≥ 1,200. `anyembed` sets `n_ctx = n_batch = n_ubatch = max_tokens`, and the
  prior doc measured bge-m3 GGUF at 25.4 chunks/s at n_batch 512 and 22.7 at 1,024 (−11%). So this
  costs roughly +10–15% on every chunk, ≈ +6–9 min a build (estimate).
- Route only the > 512-token chunks (2%, mostly tables) through a second instance with a larger
  context.
- Or accept the truncation and document it.

Vectors of chunks ≤ 512 tokens do not change. `BUILT_MARKER` (`model:dim:schema:fts`) does not carry
`max_tokens`, so either extend the marker and re-embed only the truncated rows, or bump
`SCHEMA_VERSION` for a full rebuild. State the reranker's 512 limit beside the chunk size too.

| # | spike | change | experiment that proves or refutes it | index-time cost |
|---|---|---|---|---|
| 1 | **Structure-aware packing + scored cuts** | Chunk on `sections.outline` (fence-aware, one parse rule, as retrieval-beyond §3.2 already asks). Merge a section under ~200–300 chars into its neighbour under the same parent heading, keeping the first section's id. Cut long sections at qmd's best-scored break, not a fixed offset. Overlap 150 → 0 or ~60 | (a) `tests/retrieval_eval` before/after: gate = no class down > 1 point, Recall@20 not down (it only touches the short-entity side). (b) **New long-doc slice**: ~30 fictional long artifacts / transcripts (5–30k chars) with ~40 section-graded queries, nDCG@10 and section-level Recall@20, current vs packed. (c) The owner's private real-vault questions, read-only | −11% chunks (103,828), tokens +0.6%, −10% if overlap goes to 0. Net ≈ −5 to −10 min on a full build (estimate), one rebuild |
| 2 | **Entity-aware rows** | Per entity, one **field row** (kind-declared scalar fields rendered `status: blocked · owner: Robin Vale · date: 2026-09`) and one **neighbourhood row** (`decisions → Pick a mover; owner → Robin Vale`, ≤ N links by type), each with the entity's `node_uri` and header | `tests/retrieval_eval`: target classes recency (0.567), multihop (0.839), fuzzy_decision (0.810); gate +2 overall with no class down > 1. Ablate each row type separately; also run with the graph leg off, to see whether the neighbourhood row duplicates the graph leg | +~15k short rows (+12% chunks, < +2% tokens). Rows change when links change, so reindex on link writes: a write-path cost, not a build cost |
| 3 | **Long-body granularity** (after #1) | For `artifact` and `call` only: 2,000-char packed chunks (≥ 1,024-token embedder), versus small-to-big (keep 1,100-char match chunks and hand the reranker the enclosing section, trimmed to its window) | The long-doc slice from #1(b) plus the private set: nDCG@10, section Recall@20, reranker p95 latency. Refute if needle-type queries lose > 1 point (Late Chunking §4.2 and the 2025 chunk-size study both predict that risk) | 2,000-char chunks: −51% chunks overall, tokens −4%, but 1,024-token sequences. Small-to-big: no index cost, only rerank-time tokens |

Not recommended now: semantic chunking (refuted on real documents, costs a second embedding pass);
late chunking (CLS-pooled bge-m3, documents past 8k tokens, no in-domain evidence); propositions
(supervised retriever, so a small gain; our kinds already are propositions); ColBERT (53 GB). LLM
contextual retrieval stays E10: a pack job, tried only if #1–#3 leave context misses on the private set.

## Sources

- qmd @ `93d211f`: `src/store.ts` (L166-173 constants, L222-262 break patterns, L269-298 fences,
  L313-349 cutoff, L418-474 chunker, L2040 / L2454-2465 raw content into the embed loop,
  L3490-3519 title, L3840-3936 token chunker), `src/llm.ts` L112-119, `CHANGELOG.md`; tag `v2.8.3`
  diffed against main.
- Owner's qmd index (copy): scratchpad `index.sqlite`; a2kay index `~/.config/a2kay/default/search.sqlite`.
- a2kay: `src/a2kay/services/search/chunk.py`, `index.py`, `embed.py`, `rerank.py`, `fuzzy.py`;
  `anyembed/llamacpp.py` (installed package); `tests/retrieval_eval/anchors.yml`.
- Jimeno Yepes et al. (Unstructured, vendor), Financial Report Chunking for Effective RAG, 2024: https://arxiv.org/abs/2402.05131
- Qu, Bao (Vectara), Tu, Is Semantic Chunking Worth the Computational Cost?, 2024: https://arxiv.org/abs/2410.13070
- Chroma, Evaluating Chunking Strategies for Retrieval (tech report, vendor), 2024: https://www.trychroma.com/research/evaluating-chunking
- Günther et al., Late Chunking, v3 2025: https://arxiv.org/abs/2409.04701
- Conti et al., Context is Gold to find the Gold Passage (ConTEB), 2025: https://arxiv.org/abs/2505.24782
- Reconstructing Context (late chunking vs contextual retrieval), 2025: https://arxiv.org/abs/2504.19754 (abstract only read)
- Anthropic, Contextual Retrieval, 2024 (vendor benchmark): https://www.anthropic.com/news/contextual-retrieval
- Chen et al., Dense X Retrieval, 2023: https://arxiv.org/abs/2312.06648
- Chunk-size study (chunk size vs dataset and embedder), 2025: https://arxiv.org/abs/2505.21700 (abstract only read)
- Chen et al., BGE M3-Embedding, 2024: https://arxiv.org/abs/2402.03216
