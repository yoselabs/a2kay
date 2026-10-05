## Context

On main, `find(text=…)` ranks in three tiers: `name` (the graph's `node_key`), `text` (every word
and exact term in the entity, RRF of BM25 and cosine over that set) and `related` (OR-BM25 and
cosine over chunks, RRF), the last offered only when the first two are empty. The embedder is
`bge-small-en-v1.5` (English only); there is no reranker, no graph signal and one phrasing per
call. The research note `docs/research/retrieval-beyond-qmd.md` proposed a separate `recall` tool;
Alex decided instead (2026-10-05) to grow `find`: `text` takes a list of phrasings, rows carry
passages and linked entities, the exact tiers and `total` stay as they are, the `related` tier
gets the new pipeline, English is the headline metric, extra latency is accepted.

The spike `spike/retrieval-ladder` ran each candidate stage on `make eval-retrieval`
(`tests/retrieval_eval/`: 378 fictional entities, 108 graded queries in ten categories, 93
English and 15 Russian). The runner gained `--lang`, a by-language table and an English-only
per-category table, `--phrasings`, `--set` (the tier's knobs) and `--embedder`.

## Goals / Non-Goals

**Goals:**
- English nDCG@10 up, every category held (no category down by more than one point).
- `name`, `text` and `total` unchanged in membership; exact-only texts never load a model.
- Russian and cross-lingual queries not worse.

**Non-Goals:**
- A new tool, a server-side generative model, query rewriting on the server.
- Recency ("latest X") and date-aware ranking — the eval's weakest category, a planner's job.
- Russian stemming, learned sparse retrieval, the corrective widening pass, `coverage`.

## The ladder

Gate: keep a step only if English nDCG@10 rises by two points and no English category drops by
more than one. Each step is measured on the stack kept so far. "EN" is every English query (93,
including 12 English questions whose answers are Russian notes); "EN mono" leaves those 12 out;
latency is the wall time of the `find` call, warm, M3 Max (models on MPS; the shipped embedder
runs on CPU through `anyembed`, see Risks).

| step | what | EN nDCG@10 | EN mono | overall | RU | multihop | crosslingual | p50 / p95 ms | kept |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| E0 | main | 0.591 | 0.660 | 0.580 | 0.515 | 0.277 | 0.134 | 18 / 21 | baseline |
| E0b | related tier fills the page after name/text | 0.601 | 0.671 | 0.593 | 0.542 | 0.277 | 0.134 | 17 / 20 | yes, structural (+1.0; can only append rows) |
| E1 | chunk context header in the embedding (bge-small) | 0.598 | 0.668 | 0.588 | 0.528 | 0.277 | 0.142 | 16 / 19 | no (−0.3; paraphrase −4.0) |
| E2 | reranker bge-reranker-v2-m3, pure order, top 30 × 2 passages | 0.683 | 0.756 | 0.672 | 0.605 | 0.312 | 0.210 | 1153 / 1741 | **yes** (+8.2) |
| E2' | reranker Qwen3-Reranker-0.6B (seq-cls) | 0.679 | 0.751 | 0.669 | 0.605 | 0.302 | 0.213 | 3102 / 6193 | no (same quality, 3× slower) |
| E2'' | bge reranker, qmd position-aware blend | 0.609 | 0.675 | 0.601 | 0.554 | 0.277 | 0.166 | 634 / 853 | no (the blend keeps the fused order) |
| E2''' | E2 + context header | 0.693 | 0.758 | 0.679 | 0.590 | 0.304 | 0.236 | 690 / 945 | no (+1.0; keyword −2.7) |
| E3a | graph leg fused, no boost | 0.689 | 0.763 | 0.679 | 0.617 | 0.378 | 0.219 | 582 / 783 | no (+0.6; the reranker demotes it) |
| E3b | graph leg + boost decaying down the graph's order | 0.732 | 0.812 | 0.716 | 0.617 | 0.892 | 0.219 | 577 / 757 | no (recency −1.7) |
| E3 | graph leg + flat boost (0.5) of its answers | 0.728 | 0.808 | 0.713 | 0.617 | 0.840 | 0.219 | 577 / 803 | **yes** (+4.5) |
| E4a | embedder bge-base-en-v1.5 | 0.731 | 0.801 | 0.714 | 0.605 | 0.839 | 0.248 | 593 / 840 | no (paraphrase −4.7) |
| E4 | embedder **bge-m3** | 0.854 | 0.840 | 0.868 | 0.960 | 0.839 | 0.945 | 495 / 743 | **yes** (+12.6; EN mono +3.2) |
| E4b | embedder Qwen3-Embedding-0.6B | 0.833 | 0.826 | 0.850 | 0.951 | 0.843 | 0.895 | 506 / 838 | no (paraphrase −5.5) |
| E4c | embedder granite-embedding-311m-multilingual-r2 | 0.860 | 0.846 | 0.872 | 0.944 | 0.848 | 0.937 | 529 / 969 | no (keyword −2.2, paraphrase −2.2) |
| E4' | E4 + context header | 0.868 | 0.855 | 0.881 | 0.960 | 0.838 | 0.949 | 488 / 627 | no (+1.4, under the bar; recency +12.8) — **open decision** |
| E5 | caller phrasings (2 per paraphrase / fuzzy query) | 0.858 | 0.844 | 0.872 | 0.960 | 0.839 | 0.945 | 459 / 678 | ships as Alex's API (+0.4; paraphrase +2.3) |
| E5' | E5 + a translation for every cross-lingual query | 0.858 | 0.844 | 0.872 | 0.960 | 0.839 | 0.945 | 548 / 954 | no gain (bge-m3 already crosses) |

Per English category, main → kept stack (E4): exact_id 0.874 → 0.890, exact_phrase 0.845 →
0.845, keyword 0.806 → 0.867, paraphrase 0.543 → 0.843, crosslingual 0.127 → 0.950, name_script
0.839 → 0.954, fuzzy_decision 0.638 → 0.810, multihop 0.277 → 0.839, recency 0.211 → 0.506,
decoy 0.905 → 0.986. Russian: crosslingual 0.144 → 0.937, name_script 0.674 → 0.946, keyword
0.979 → 1.000, exact_phrase 1.000 → 1.000, recency 0.741 → 0.995.

As first wired on the spike (bge-m3 through `anyembed` on CPU, reranker on MPS) the full eval
reproduced E4 exactly — EN 0.854, overall 0.869, RU 0.960 — at 714 / 978 ms p50 / p95.

As shipped (Alex, 2026-10-05: on by default, quality first): bge-m3 as GGUF Q8_0 on llama.cpp
Metal, the context header on (D6), reranker on MPS off the event loop:

| run | EN | EN mono | overall | RU | p50 / p95 ms |
|---|---:|---:|---:|---:|---:|
| GGUF, header off | 0.854 | 0.840 | 0.869 | 0.960 | 404 / 567 |
| **GGUF, header on (shipped)** | **0.867** | **0.854** | **0.880** | **0.960** | 447-554 / 582-762 |
| shipped + the eval's phrasings | 0.870 | 0.857 | 0.883 | 0.960 | 574 / 772 |

Latency runs had the 1-minute load average at 6-12 (other processes on the machine); quality
numbers are deterministic. The GGUF embedder reproduces the PyTorch E4 numbers exactly with the
header off (`docs/research/embedder-speed-quality.md`).

What the rerank does to candidates: with the reranker off, bge-m3 reaches English Recall@20 0.859
(bge-small 0.716) and nDCG@10 0.672; the reranker turns the same candidates into 0.854. The
embedder decides what is found, the reranker what comes first.

## Decisions

**D1. The related tier fills the page (E0b).** On main one lexical hit shut out every semantic
answer (`k04 connection pool` returned one of three answers). Filling after the exact rows can
only append rows, so no query loses; `total` still counts `name` and `text` only. Not after the
matches of a one-word text — a lookup ("Fabrikam", `tests/coldvault` q17) whose answer is exactly
what says the word; no eval query moved. Never for an
exact-only text, never with `order`.

**D2. `text` is a string or a list; the first phrasing is the question.** It alone decides
`name`, `text` and `total`, so the exact contract does not depend on how many rewrites a caller
sends. Every phrasing adds a BM25 leg and a cosine leg to the related fusion (first ×2, others
×1, qmd's weighting); the reranker reads the first. Blank and repeated phrasings are dropped; the
cursor is bound to the list. Measured gain is small (+0.4 EN, +2.3 paraphrase) because bge-m3 and
the reranker already absorb paraphrase; the list is what lets a caller translate or decompose
without a second call.

**D3. Reranker `bge-reranker-v2-m3`, pure order, top 30 entities × 2 passages.** Apache-2.0,
EN + RU, a plain cross-encoder (`AutoModelForSequenceClassification`). Qwen3-Reranker-0.6B
matched it at 3× the latency. The qmd blend (0.75/0.60/0.40 by rank) kept the fused order and
lost most of the gain. Input is the chunk under its context header (kind · title · parent title ·
heading path) — the header is read by the reranker even though the embedder does not use it.
On by default (D9 of the research); `SETTINGS.rerank = None` turns it off.

**D4. Graph leg with a flat boost of its answers.** Linking: every 1-3 word span of the
question that is exactly a name (`nodes_named`), and every capitalised word of ≥3 letters that
opens a title (`Robin` → *Robin Vale*), possessive `'s` dropped. Spread: two steps of
personalized PageRank (α 0.5) from the seeds over every edge both ways, body mentions weighted
0.5. The first kind the question names ("decisions in projects Robin owns" → decision) marks the
reached entities of that kind as answers. The leg is fused as one RRF leg (weight 1) and its
answers gain 0.5 after the rerank — all alike: a boost decaying down the graph's order won
multihop by 5 more points and cost recency 1.7 (gate). Known limit: stakeholder roles do not
survive into edges (`stakeholders` become `mention`s), so a reviewer's projects are reached like
an owner's — m01 keeps two decoys in its top five.

**D5. Embedder `bge-m3`, as GGUF Q8_0 on llama.cpp.** The only candidate that passed the gate:
+12.6 EN, +3.2 EN mono, Russian +44.5. MIT; CLS pooling, 1024-d, no query instruction.
granite-r2 scored a little higher overall but lost keyword and paraphrase; Qwen3 lost paraphrase.
It ships as `ggml-org/bge-m3-Q8_0-GGUF` on `llama-cpp-python` 0.3.36 (Metal): cosine >= 0.9996
per vector against the transformers model, the same eval numbers, ~1.2 GB resident against ~5 GB,
seconds to load, ~8 ms per query embedding (`docs/research/embedder-speed-quality.md`). One
encoding for both sides: CLS pooling, L2-normalized, truncation at 512 tokens keeping the special
tokens, one sequence per decode (`n_ctx = n_batch = 512`; bigger batches ran slower on Metal).
The model id names the quantization (`ggml-org/bge-m3-q8_0`), so the built marker and the
embedding cache never mix Q8 vectors with fp32 ones. The backend is promoted to the shelf as
`anyembed.LlamaCppEmbedder` (v0.2.0, the `[llamacpp]` extra); a2kay holds a verbatim copy
(`services/search/gguf.py`) until that tag exists. llama.cpp's Metal teardown aborts the process
when a model is freed during interpreter teardown, so a loaded model is closed `atexit`.

**D6. Each chunk is embedded under its context header (Alex, 2026-10-05).** kind · title ·
parent title · heading path, the header the reranker reads. Re-measured on the shipped GGUF
embedder: EN 0.854 -> 0.867, EN mono 0.840 -> 0.854, overall 0.869 -> 0.880, RU held; recency
+12.5, fuzzy_decision +2.8, no category down by more than 0.2. Under the ladder's +2 bar, kept
on Alex's call: free at query time.

**D7. Rows carry `passages` and `related`; `snippet` goes.** A text-query row carries up to two
passages `{section, text}` (the best chunks: the text tier's by BM25, the related tier's in
reranker order; a section id is the one `read(ref, section)` opens — a heading slug deduped as
`read` dedupes it, or `lines:A-B` outside any heading; none for a frontmatter statement) and up
to three linked entities `{ref, title, type, edge}` — those also in the results first, then
declared links and containment, then body mentions. `snippet` was the first passage's text and
is dropped from `find` rows (the spoke `search` keeps it). Each neighbour carries `dir`
(Alex, 2026-10-05): `out` when the row's edge points at it, `in` when its edge points at the
row — without it `contained_in` read both ways. The page is trimmed (wire bytes below): a second
passage only when it opens another section, passage text at most 160 characters without the
headings the chunk opens with (the section names them; the first is mostly the title again),
neighbours only on the first ten rows.

**D8. Where the work runs.** The candidates (BM25, cosine, graph legs, the reranker's passages)
are read on the event loop, as before; only the cross-encoder call leaves it, in a joined worker
thread (`fuzzy.rerank`, `Retrieval.page` is async). One call at a time on the one model. The
query embedding already ran in a thread; it shares the llama.cpp context with the indexer, so a
query waits behind at most one batch (`EMBED_BATCH` 16, down from 64).

**D9. Entities are embedded first.** The warm service embeds in the order entities (every kind
but these), calls, artifacts, markdown no kind places — an expression index on the pending rows
(`SCHEMA_VERSION` 4), so the next batch is a range read, not a sort. Keyword search works
throughout; the `related` tier's dense leg serves whatever is embedded.

**D10. An embedding cache outside the index.** `embed-cache.sqlite` beside `search.sqlite`, keyed
by (model id, sha256 of the exact text embedded, header included); a rebuild after damage, a
schema bump or a tokenizer change reads the vectors back instead of re-embedding the vault. LRU
past 500k rows; the first full pass after a build prunes the rows it did not use. Promoted with
the embedder as `anyembed.EmbeddingCache`.

## Wire bytes (E6)

Measured as an agent receives them (in-memory `fastmcp.Client`, compact JSON, as
`tests/contracts/test_mcp_tool_list.py` does):

- Tool list: 7,935 B → 7,978 B (+43 B, the `text` list schema) → 8,294 B shipped (the description
  names the list form, passages and related entities); budget 12,288 B.
- A text-query `find` page (limit 20) over the 108 eval queries: main 5,133 B mean; spike
  8,851 B mean / 10,922 median / 14,025 max (with `dir`, before trimming); shipped 7,415 /
  9,008 / 10,980 B (+44 % over main). Of the trimmed page, passages are ~38 % and neighbours
  ~28 %; past the tenth row neighbours are gone.

## Scale run (6,000 fictional entities)

The serve warm service over the scale fixture vault (6,002 files, 39 MB of generated text, 21,207
chunks, all of them entities — the fixture has no calls or artifacts), M3 Max, load 5-13:

- Lexical build 6.1 s; keyword search works from there on.
- First chunk embedded 46 s after the warm service started (the GGUF load, beside the first
  `find` loading the reranker); every chunk embedded at 606 s — 35 chunks/s.
- A rebuild of the index reads all 21,207 vectors from the cache: 8.9 s instead of 606 s. The
  cache file is 100 MB, the index 117 MB.
- RSS: 1.4-1.5 GB while embedding and after (GGUF + reranker loaded); peak 5.4 GB, at the
  reranker's load (its fp32 weights are read before the fp16 copy moves to MPS).
- `find(text=…)` while the vault is being embedded: 3.0-3.6 s (the reranker shares the GPU with
  llama.cpp, and the query embedding waits behind a batch); the first call, loading the
  reranker, 45 s. After: 1.4-2.0 s, of which the reranker is 1.7 s — 60 passages of the
  fixture's dense 1,100-char chunks at up to 512 tokens each, against ~0.45 s on the eval's
  short notes. The fixture's word salad is a pessimistic case; a shorter reranker input is the
  lever if real vaults show the same.

## Risks / Trade-offs

- [CPU-only hosts] → llama.cpp runs bge-m3 on CPU too (the image builds it); the reranker on CPU
  is seconds per call. `SETTINGS.rerank = None` is the escape hatch.
- [Indexing time] → ~25 chunks/s on Metal (about 50 min for an 85M-char vault); the cache makes
  it once per vault, not once per rebuild. See the scale run below.
- [Query waits behind a batch] → the query embedding and the indexer share one llama.cpp
  context; a query waits at most one 16-chunk batch (~0.6 s) while the vault is being embedded.
- [RAM] → bge-m3 GGUF ~1.2 GB resident (weights mmapped), the reranker ~1.1 GB fp16 on MPS.
- [llama.cpp builds from source] → `llama-cpp-python` has no macOS/Linux wheel on PyPI for this
  build; install compiles llama.cpp (~1 min; uv caches it); the image installs a compiler.
- [Tests load bge-m3] → the `model`-marked tests embed with the real GGUF model (a few seconds).
  The reranker never loads in the suite (`tests/conftest.py` stubs `rerank.score`).
- [Eval is small] → 93 English queries; one query moves a category of eight by ~1.2 points.
  The gate is coarse; the large steps (E2, E3, E4) are far beyond noise, the small ones are not.
- [Graph leg false positives] → a capitalised common word that opens a title seeds the walk; the
  boost applies only when a kind is also named, which bounds the damage (decoy held at 0.986).

## Migration Plan

`SCHEMA_VERSION` 4 and the model in the built marker: every index is cold once and rebuilds and
re-embeds in the warm service, entities first; from then on a rebuild reads the embedding cache.
`scripts/prefetch_assets.py` bakes the bge-m3 GGUF and the reranker; `scripts/offline_smoke.py`
loads both offline.

## Open Questions

- Tag the shelf's `anyembed` v0.2.0 (`work/anyembed-llamacpp`), then swap a2kay's copies
  (`services/search/gguf.py`, `embed_cache.py`) for the package.
- Promote the reranker seam to the shelf as `anyrerank`.
- Chunk boundaries on `sections.outline` (task 2.3) and the image build (task 5.4) are deferred.
