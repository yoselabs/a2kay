# Embedding plan for the container (2026-10-23/25)

Decision: ADR 0073 (proposed). Bead a2kay-6x01.35.
Question: ~131k chunks at "0.3-1.3 chunks/s" is 28-120 h on a CPU host (review-find-real, 2026-10-21). What is
the real rate, what already persists, does a find stay usable during the first build, and what shortens
the time to useful semantic coverage?

**Verdict.** The 0.3-1.3 figure is a contended number: eight llama.cpp threads on a box other processes
share (cpu_util 0.2-0.4). Clean, 4 threads, the shipped embedder does 8.5-8.9 chunks/s on 176-token chunks
(4.3 h for 131k); through the whole pipeline at load 5 it did 2.7 (13 h). Persistence already works. The
real defects are that a find during the pass takes 4-12 s, the order embeds the least useful chunks first,
and nothing says how far the pass is.

## Method and caveats

- Box: this devbox, Ryzen 9 9950X3D, 8 CPUs given to the container, AVX512-VNNI present, CPU only. Other
  agents ran test suites and evals on it all through the measurement: **the 1-minute load average is
  recorded with every number and is rarely under 4.** A rate is only trusted when `cpu_util` (process CPU
  time / wall / threads) is 0.9 or more; runs under 0.6 are shown as the contended case, not discarded.
- Chunks: the `--corpus long` generator (`src/evals/retrieval/longform.py`): 2,484 chunks of 600-1,100
  characters, ~30% Cyrillic, with tables and lists; with the context header a chunk is 176-210 tokens on
  average (none over 512). The repo has no 20k-entity generator; for scale the long vault was copied 52
  times (19,658 files, 119,988 chunks; the copies sit outside any kind folder, so they are unplaced
  documents and make the lexical build a lower bound).
- Real vault: never read. Fictional data only.
- Scripts were scratch (variants, bench, quality driver); ticket a2kay-6x01.35.7 makes them an eval.

## 1. Where 0.3-1.3 chunks/s came from

Not in a note or ADR: only the bead title. It matches this box under contention. Same code, same chunks,
8 threads (the wheel sets `n_threads_batch` to every core), a loaded box:

| threads | cpu_util | chunks/s | load |
|---|---|---|---|
| 8 | 0.30 | 0.34 | 7.8 to 16.5 |
| 8 | 0.35 | 0.22 (batch 1) | 14 to 17.8 |
| 8 | 0.23-0.24 | 0.46 | 17 to 22 |
| 4 | 0.38 | 0.51 | 9 to 14 |
| 4 | 0.23 | 0.73 | 19 to 20 |

The same configurations measured with the CPU free to them gave 8.5-8.9 (4 threads). OpenMP threads that
spin-wait on a barrier collapse when one of them is descheduled: the rate falls by 10-20x, far more than
the CPU share lost. This is the number the VPS will see whenever finds, the reranker, git or a job run
while the pass does.

## 2. Idle rate of the shipped embedder (llama.cpp Q8_0, AVX2 wheel, `embeddinggemma-300m`)

Clean runs only (cpu_util >= 0.9), 48 chunks, mean 176 tokens, max_tokens 512 unless stated:

| threads | batch | chunks/s | tokens/s | cpu_util | load |
|---|---|---|---|---|---|
| 4 | 16 | 8.46 | 1,490 | 0.93 | 5.8 |
| 4 | 1 | 8.91 | | 0.95 | 14 |
| 4 | 32 | 6.86 | | 0.84 | 12 |
| 2 | 16 | 4.97 | | 0.96 | 6 |
| 6 | 16 | 4.64 | | 0.68 | 5 |
| 8 (the shipped default) | 16 / 8 / 1 / 32 | 1.2 / 1.9 / 2.3 / 1.8 | 200-400 | 0.60-0.65 | 2-6 |
| 4, max_tokens 256 | 16 | 10.07 | | 0.90 | 19 |
| 4, max_tokens 128 | 16 | 17.2 | | 0.94 | 15.7 |

- **Batch size does nothing** for llama.cpp here (1, 8, 16, 32 equal at equal CPU share): each text is its
  own sequence. A small batch costs no throughput and shortens the time the embedder lock is held.
- **4 threads beat 8** by 4x and 2 threads give 60% of 4. Eight threads on 8 CPUs leave no room for
  anything else and spin-wait badly (section 1). With a 210-token sample the clean 4-thread rate was 4.5.
- Through the whole pipeline (index select, embed, cache write, vector store; real `embed_pending`
  path, 4 threads, load 5.5, long corpus): 2,484 chunks in 906 s = **2.74 chunks/s**.
- Native build: llama-cpp-python 0.3.36 built with `-DGGML_NATIVE=ON` reports AVX512, AVX512_VNNI and
  AVX512_BF16; the shipped CPU wheel reports AVX2 only (and the image has no compiler). The A/B ran at
  cpu_util 0.3 and gave no usable difference; not measured clean, left open.

## 3. Alternatives for the embedder

ONNX Runtime int8 of the same model (`onnx-community/embeddinggemma-300m-ONNX`, `model_quantized.onnx`),
sorted by length, padded per batch. onnxruntime is already a dependency (rerankers) and picks
AVX512-VNNI kernels at run time.

| engine | threads | batch | chunks/s | cpu_util | load |
|---|---|---|---|---|---|
| ONNX int8 | 4 | 8 | 11.34 | 0.89 | 9.3 |
| ONNX int8 | 4 | 32 | 7.09 | 0.95 | 7.9 |
| ONNX int8 | 4 | 1 | 6.40 | 0.83 | 8.5 |
| ONNX int8 | 2 | 8 | 7.82 | 0.97 | 7.5 |
| ONNX int8 | 8 | 8 | 12.01 | 0.74 | 10 |
| ONNX int8, max_tokens 256 | 4 | 8 | 13.91 | 0.94 | 7.7 |
| multilingual-e5-small int8 (118M, 384-d) | 4 | 8 | pipeline 24.6 (2,484 in 101 s) | | 4 |

Fidelity: ONNX int8 vectors against the GGUF's, cosine mean 0.94, min 0.86: the vectors are not
interchangeable, so a switch is a new model name and a full re-embed. Retrieval quality (below) is the
test, not cosine.

Pipeline: ONNX int8 embedded the 2,484 chunks in **410 s (6.1 chunks/s, load 11)** against 906 s (2.74,
load 5.5) for the GGUF.

## 4. Quality on the long corpus (108 queries, fictional)

Real rerankers ("full") and embedding leg alone (rerank off). nDCG@10 / Recall@20 / MRR.

| configuration | chunks embedded | full | rerank off |
|---|---|---|---|
| lexical only (nothing embedded) | 0 | 0.6185 / 0.667 / 0.703 | |
| shipped GGUF, everything | 2,484 | **0.7961** / 0.914 / 0.833 | 0.7310 / 0.917 / 0.729 |
| ONNX int8, everything | 2,484 | 0.7971 / 0.919 / 0.846 | 0.7325 / 0.913 / 0.733 |
| e5-small int8, everything | 2,484 | | 0.6304 / 0.749 / 0.649 |
| GGUF, embedder max_tokens 256 | 2,484 | | 0.7334 / 0.917 / 0.730 |
| GGUF, embedder max_tokens 128 | 2,484 | | 0.7273 / 0.918 / 0.717 |
| skip inbox + journal | 1,628 | 0.7794 / 0.886 / 0.822 | 0.7252 |
| skip conversation | 2,145 | | 0.7127 |
| skip inbox, journal, conversation | 1,289 | | 0.7038 |
| skip person + org | 2,344 | | 0.7265 |
| 25% embedded, newest first | 621 | 0.7399 / 0.823 / 0.821 | 0.6581 |
| 50% embedded, newest first | 1,242 | | 0.6755 |
| 25% embedded, shipped order (kind rank, path) | 621 | | 0.5432 |
| 50% / 75%, shipped order | 1,242 / 1,863 | | 0.5620 / 0.6399 |
| 25% / 50% embedded, most-linked first | | | 0.5651 / 0.5952 |
| 25% / 50% embedded, random | | | 0.5601 / 0.6173 |

Reading it:
- Semantic is worth 0.18 nDCG@10 (0.6185 to 0.7961) with rerankers: lexical-only is a real degradation,
  which is why `semantic: partial` must stay honest.
- **Newest-first gets 68% of that lift from 25% of the chunks** ((0.7399-0.6185)/(0.7961-0.6185)). The
  shipped order (entities, conversations, docs, others, then path order) is no better than random at 25%.
  The eval gives dates to a minority of kinds, so this understates a real vault where most notes are dated.
- Skipping inbox + journal drops 34% of the chunks for -0.017 (full) / -0.006 (rerank off). Skipping
  conversations costs more (-0.018); person + org cost -0.0045 for 6% of the chunks. Which kinds "gain
  nothing" depends on the owner's vault; the eval's mix is not the real one. The cost is a knob, not a default.
- ONNX int8 matches the GGUF on quality; e5-small loses 0.10 (rerank off) and is rejected.
- `max_tokens` 256 costs nothing on this corpus (+0.003) and 128 costs 0.004 (rerank off): chunks average
  176 tokens, so only the longest lose text. The clean rates show 1.2x (256) and 2x (128). But the
  embedder reads long chunks whole on purpose (a2kay-g5f6 fixed silent truncation at 512), and a real
  vault has long table chunks the eval lacks, so a lower limit is a measured-here, unproven-there lever:
  not part of the plan.

## 5. What persists, and what a restart embeds

Paths: `search.sqlite` and `embed-cache.sqlite` sit in `derived_root` = `$A2KAY_CONFIG_HOME/a2kay/<instance>`,
which in the image is the `config` volume (`/data/config`, Dockerfile, ADR 0066). They survive restart and
container recreation; losing the volume loses them (the vault volume is only the clone).
The cache key is (model name, sha256 of the exact embedded text, header included); the index's built marker
is model name + dim + schema + FTS config.

Counted with a hashing embedder that counts calls, long corpus (2,484 chunks, 2,436 distinct texts):

| step | embedder texts |
|---|---|
| first embed | 2,436 (cache rows 2,436) |
| restart on a built, embedded index (new `SearchStore`, `embed_pending`) | **0** (pending 0, semantic None) |
| index file deleted, cache kept, rebuild | **0 recomputed** (cache hits) |
| 50 notes edited (347 chunks in them) | **50** (only the changed text; siblings hit the cache) |
| reindex sequence (every file rewritten, `emb` NULL, refill) | 0 recomputed, 2,484 chunks refilled from cache at 2,347 chunks/s |

- Model change: built marker differs, whole index rebuilt, the new model embeds everything (cache keyed by
  model); the old model's rows are pruned by the first full pass. Chunking or header change: only texts
  whose bytes changed miss.
- Boot with nothing pending: one throwaway query embedding (0.3 s load), no document embedded.
- No persistence bug found. One cost: `update_files` writes every chunk with `emb` NULL, so
  `admin.reindex` (and an ontology change, which runs it) puts `semantic` at `off` for the whole vault until
  the cache refills it: ~1 min at 131k chunks (2.3k chunks/s), pointlessly (ticket .4).
- Storage at scale (120k chunks): index 206 MB without vectors, 655 MB with; the cache holds a second copy
  of each vector, 3.1 KB per distinct text, ~400 MB at 131k. About 1.1 GB at 131k chunks in the volume.
- `settle_cache` prunes only after a build or walk, so edits grow the cache until the 500k-row LRU cap.

## 6. Readiness during the first build

Lexical first build (fake embedder, nothing else):

| corpus | chunks | lexical build | note |
|---|---|---|---|
| typed long vault | 2,484 | 0.9-1.3 s | 1.9-2.7k chunks/s, load 8.5 |
| 52 copies, 19,658 files | 119,988 | 41.3 s (2.9k chunks/s), RSS 349 MB | load 3.5; lower bound |

So at 131k chunks text search is ready about a minute after the first start (excluding clone and graph).
Lexical finds at 120k chunks: p50 5 ms (the first call 2.5 s). A scan of all vectors costs 300-400 ms per
find at 120k chunks (768-d, load 8): partial coverage also makes finds cheaper.

Real models, long corpus, 12 queries, loop lag sampled every 10 ms (find is the shipped verb with
rerankers warm):

| phase | embedder | find p50 | find max | semantic | load |
|---|---|---|---|---|---|
| lexical only, nothing embedded | not loaded | 132 ms (288 ms at load 4) | 3.0 s (first, warms) | `off` | 4-10 |
| during the pass, batch 16, 8 threads | busy | **12.1 s** | **20.4 s** | `partial` | 7.9 |
| during the pass, batch 2, 4 threads | busy | **4.1 s** | 9.5 s | `partial` | 13.9 |

- The flag is honest (`off`, then `partial`) and lexical answers come at once before the pass.
- The event loop is not starved: lag p50 0.3 ms, max 35 ms. The cost is in threads: the query embedding
  waits on the embedder lock behind a batch, and eight spinning llama.cpp threads take CPU from the
  rerankers. Pass rate while those finds ran: 0.99-1.05 chunks/s at load 8-14.
- Smaller batch and fewer threads cut the find cost by 3x and are free for throughput (section 2); not
  yet enough (4 s). The pass must also pause while a find runs (ticket .2).

## 7. The plan's numbers: time to coverage for 131k chunks

Rates are per chunk of ~176-210 tokens, 4 embedding threads, leaving 4 CPUs to finds. "Clean" is the
microbench, "pipeline" the measured whole path (box at load 5-11). The VPS is the same CPU class and the
same 8 CPUs; a shared VPS would sit between the two columns.

| plan | chunks | clean | pipeline |
|---|---|---|---|
| shipped (GGUF, as is) | 131,000 | 4.3 h (8.5/s) | 13.3 h (2.74/s) |
| + skip inbox/journal-like kinds (-34%) | 86,500 | 2.8 h | 8.8 h |
| ONNX int8 | 131,000 | 3.2 h (11.3/s) | 6.0 h (6.1/s) |
| ONNX int8 + skip | 86,500 | 2.1 h | 3.9 h |
| first 25%, newest first, GGUF | 32,750 | 1.1 h | 3.3 h |
| first 25%, newest first, ONNX int8 | 32,750 | 0.8 h | 1.5 h |
| 5,000-note bulk import (~33k chunks), ONNX int8 | 33,000 | 0.8 h | 1.5 h |
| a day's 50 changed notes (50 to 347 chunks) | 50-347 | 6-41 s | 8 s-2 min |

The 28-120 h of the bead is the contended 8-thread case (section 1) and is not what a plan should assume.

## Rejected

- **Prebuilt embeddings shipped with the image or the vault repo**: stale the day a note changes; keyed by
  text they would also have to ship the owner's content-derived vectors, and a vault is private. The cache
  already is the right shape (text hash keyed) and travels with the volume.
- **A faster host (GPU, Mac)**: breaks the stated requirement (GPU-less VPS, CPU only). The Mac Metal path
  stays for the owner's laptop (about 68 chunks/s earlier measurement, bead p0h0.14).
- **A smaller model (e5-small int8)**: 9x faster but nDCG@10 -0.10; worse than waiting.
- **Eight embedding threads (the current default)**: 4x slower than 4 once anything else runs.
- **Waiting for full coverage before serving**: lexical is ready in ~1 min and carries nDCG 0.62; the
  pass is background work.
- **Most-linked-first ordering**: no better than random at 25% on this eval (0.565 against 0.560).
- **Skipping kinds by default**: the right kinds depend on the vault; a default would be a guess.
  Offered as a per-kind setting.
- **Lowering max_tokens as the main lever**: 1.2x at 256, 2x at 128 but cuts the text that is embedded;
  quality only measured where listed above.

## Noise in the pipeline figures

The same 2,484 chunks through the same `embed_pending` path took 906 s at max_tokens 512 (load 5.5,
2.74 chunks/s), 210 s at 256 (load 12.9, 11.8/s), 224 s at 128 (load 7.7, 11.1/s), and 410 s for ONNX int8
(load 11, 6.1/s, 8 threads). The 906 s run overlapped another agent's eval; 256 and 128 cut few tokens
(mean chunk 176), so they cannot explain a 4x gap. Read the pipeline column of section 7 as a range whose
bad end is real contention, not as a property of the model. What the data supports: a clean 4-thread
GGUF runs 8.5-11.8 chunks/s, ONNX int8 11.3 in the microbench; and either collapses to 0.3-3 when the CPU
is shared and eight threads spin. Ticket .7 exists to pin this down on a quiet box.
