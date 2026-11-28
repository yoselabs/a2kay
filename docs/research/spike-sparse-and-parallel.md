# Spikes: bge-m3 sparse leg, and parallel embedding processes

Status: measured on 2026-10-06. Nothing here is built. Machine: M3 Max, 36 GB.
Context: the owner moved a2kay from bge-m3 to embeddinggemma-300m (GGUF Q8_0, 768-d, mean
pooling) while these spikes ran (commit `1252254`). So both spikes are judged for an
embeddinggemma index. For spike A that means bge-m3 would run as a **second model** only to
produce the sparse leg. It no longer comes free from the same forward pass.

Harnesses: `scratchpad/spikes/` (session scratchpad): `m3heads.py`, `parity.py`,
`run_sparse_eval2.py`, `quality2.sh`, `longdocs.py`, `longeval.py`, `storage.py`, `parallel.py`,
`series.sh`, `compare.py`. Reports: `scratchpad/spikes/eval2/*/report.{md,json}`,
`series.jsonl`, `storage.jsonl`, `longeval.md`. Nothing in `src/` or `tests/` was changed.

## Verdict

- **Spike A, sparse leg: drop.** It lowers nDCG@10 in every arm: overall −0.8 to −5.3 points with
  the reranker, −2.5 to −7.9 without. Crosslingual takes most of the loss (−3.6 to −23.6 points
  with the reranker). With the reranker on, no category gains more than 0.6 points (under the one-query noise floor); the only
  gain is on paraphrase without the reranker (up to +7.5), and the reranker erases it. Beside embeddinggemma it would also
  cost a second model: roughly +65 min on a full-vault build (about 3.7x today's ~24 min), +1.1 to
  1.6 GB of memory, and 140-240 MB of postings.
- **Spike B, parallel processes: drop for `serve`.** For embeddinggemma, N=2 processes give
  1.36x (68 → 92.5 chunks/s), and the curve is flat after that. For bge-m3 the gain is 1.11x.
  With one process the GPU is already 87-95 % busy. The vectors are identical (cosine ≥ 0.999995).
  The gain is about 6.5 min on a full rebuild (24 → 18 min), at +0.85-1.1 GB per process. If ever,
  use it only in `admin.reindex`.

---

## Spike A: bge-m3's own sparse head

### Step 0: does llama.cpp `pooling=NONE` reproduce FlagEmbedding's lexical weights? Yes

Recipe (FlagEmbedding `BGEM3`, `finetune/embedder/encoder_only/m3/modeling.py` `_sparse_embedding`:
`token_weights = torch.relu(self.sparse_linear(hidden_state))` over `last_hidden_state`;
`inference/embedder/encoder_only/m3.py` `_process_token_weights`: for each vocab id keep the max
weight > 0, drop cls/eos/pad/unk; `compute_lexical_matching_score`: Σ over shared ids of w_q·w_d).
`sparse_linear.pt` (3,516 B) and `colbert_linear.pt` (2.1 MB) were downloaded from `BAAI/bge-m3`
into the HF cache. The head is `Linear(1024 → 1)` with a bias.

Compared on 28 texts: 10 fictional 1,100-char windows from the eval anchors, 5 Russian and 5 English
real vault chunks, and 8 queries. Reference: `XLMRobertaModel` fp32 on CPU from the cached
`pytorch_model.bin`. Candidate: `bge-m3-q8_0.gguf` with `pooling=NONE`, read back per token.
Token ids were identical on all 28 texts.

| metric (20 docs: min / mean) | GGUF on CPU | GGUF on Metal (shipped backend) |
|---|---:|---:|
| CLS (token 0) cosine vs fp32 | 0.9989 / 0.9991 | **0.9996 / 0.9997** |
| per-token cosine, mean per text | 0.991 / 0.996 | 0.996 / 0.998 |
| per-token cosine, worst token | 0.44 / 0.73 | 0.56 / 0.82 |
| lexical weights, Spearman over the union of terms | 0.993 / 0.997 | **0.997 / 0.999** |
| top-10 terms, Jaccard | 0.82 / 0.95 | 0.82 / 0.98 |
| top-20 terms, Jaccard | 0.90 / 0.97 | 0.90 / 0.99 |
| max abs weight difference (typical weight 0.11) | 0.006 / 0.013 | 0.004 / 0.007 |
| query × doc lexical score, Pearson (160 pairs) | 0.9995 | 0.9999 |
| top-1 doc per query agrees | 8 / 8 | 7 / 8 |

- The frontier doc's strict gate (per-token cosine ≥ 0.995 for every token) fails on the worst
  tokens. On Metal, 100 of 6,755 tokens fall below 0.99, and the head barely weights those tokens:
  their largest weight is 0.155, and the weights there differ by at most 0.0096 between the
  backends. Every metric the sparse score depends on passes.
- `pooling=NONE` token 0, L2-normalized, equals the shipped CLS vector (cosine ≥ 0.9999999 over
  2,000 chunks). One pass gives dense and sparse together.
- The 7/8 on Metal is a near-tie: the score correlation is 0.9999.
- **Bug, read from the source only and not reproduced:** llama-cpp-python 0.3.36 `Llama.embed`
  with `LLAMA_POOLING_TYPE_NONE` reads sequence i at `ptr[pos + j*n_embd]` and advances
  `pos += size` (tokens, not floats). Every sequence after the first in a packed batch is read at the
  wrong offset. anyembed's CLS/mean paths are not affected. The harness reads the buffer itself
  (`m3heads.GGUFTokens._decode`), and packed equals one-per-decode to cosine ≥ 0.9998.

### Step 1: a sparse leg in the related tier

Vehicle: `run_sparse_eval2.py`. It wraps the tree's own embedder (dense unchanged), computes bge-m3
lexical weights for every embedded text, and replaces `fuzzy.candidates` with a copy that adds a
sparse leg: Σ w_q·w_d over an in-memory inverted index, top 200, visibility-filtered, RRF k=60.
Arms: `add` (an extra leg per phrasing, RRF weight 1.0 or 0.3) and `replace` (sparse instead of
the BM25 leg). The text tier and the exact tiers are untouched. Each run built its sparse index
from all 773 chunks, with no chunk missing.
The trees are pinned with `git archive`: `711ad6d` (bge-m3, the last commit before the switch) and
`af11f89` (embeddinggemma, current main). The `off` arm reproduces stock `make eval-retrieval`
exactly: 0.880 for bge-m3; 0.879 for embeddinggemma via a plain `python -m tests.retrieval_eval`.

nDCG@10, 108 queries (93 EN, 15 RU):

| dense · arm | rerank | overall | EN | RU | keyword | paraphrase | crosslingual | fuzzy_dec | multihop | recency |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bge-m3 · off | on | **0.880** | 0.867 | 0.960 | 0.892 | 0.841 | 0.949 | 0.838 | 0.838 | 0.679 |
| bge-m3 · +sparse w1.0 | on | 0.827 | 0.823 | 0.854 | 0.884 | 0.822 | 0.713 | 0.842 | 0.839 | 0.560 |
| bge-m3 · +sparse w0.3 | on | 0.863 | 0.848 | 0.957 | 0.892 | 0.840 | 0.848 | 0.841 | 0.838 | 0.679 |
| bge-m3 · sparse replaces BM25 | on | 0.842 | 0.833 | 0.902 | 0.884 | 0.823 | 0.751 | 0.844 | 0.839 | 0.669 |
| gemma · off | on | **0.879** | 0.866 | 0.957 | 0.892 | 0.849 | 0.946 | 0.836 | 0.839 | 0.658 |
| gemma · +sparse w1.0 | on | 0.843 | 0.834 | 0.899 | 0.885 | 0.838 | 0.798 | 0.826 | 0.838 | 0.569 |
| gemma · +sparse w0.3 | on | 0.871 | 0.865 | 0.911 | 0.891 | 0.842 | 0.910 | 0.837 | 0.837 | 0.658 |
| gemma · sparse replaces BM25 | on | 0.857 | 0.843 | 0.945 | 0.885 | 0.851 | 0.834 | 0.826 | 0.838 | 0.648 |
| bge-m3 · off | off | **0.719** | 0.702 | 0.824 | 0.880 | 0.527 | 0.573 | 0.779 | 0.482 | 0.481 |
| bge-m3 · +sparse w1.0 | off | 0.640 | 0.636 | 0.664 | 0.879 | 0.520 | 0.270 | 0.627 | 0.385 | 0.428 |
| bge-m3 · +sparse w0.3 | off | 0.698 | 0.687 | 0.766 | 0.883 | 0.551 | 0.452 | 0.774 | 0.453 | 0.459 |
| bge-m3 · sparse replaces BM25 | off | 0.660 | 0.658 | 0.676 | 0.879 | 0.584 | 0.309 | 0.640 | 0.427 | 0.443 |
| gemma · off | off | **0.729** | 0.714 | 0.821 | 0.884 | 0.546 | 0.621 | 0.774 | 0.522 | 0.402 |
| gemma · +sparse w1.0 | off | 0.652 | 0.654 | 0.642 | 0.880 | 0.534 | 0.300 | 0.708 | 0.423 | 0.339 |
| gemma · +sparse w0.3 | off | 0.704 | 0.697 | 0.747 | 0.882 | 0.567 | 0.483 | 0.765 | 0.511 | 0.395 |
| gemma · sparse replaces BM25 | off | 0.675 | 0.671 | 0.694 | 0.879 | 0.621 | 0.338 | 0.692 | 0.455 | 0.394 |

- exact_id, exact_phrase, name_script and decoy are unchanged across arms (± one query), as
  expected: they do not go through this leg.
- **Where the loss is.** Crosslingual questions whose answer is in the other language
  (bge-m3 w1.0: c02, c04, c06 drop from 1.0 to ≤ 0.13; c14 from 0.86 to 0; c18 from 1.0 to 0.28), plus recency
  (r04, r07). Likely mechanism, not verified: bge-m3 gives small but nonzero weights to common
  subwords, so the sparse leg always returns a full 200-candidate pool, all of it same-language
  noise for a question answered in the other language. With equal RRF weight that pushes the
  dense-found answer out of the rerank depth of 30. a2kay's BM25 leg drops stopwords and finds
  little in that case, so it adds less noise. A score floor on the sparse leg is untested.
- The only gains are on paraphrase without the reranker: +2.1 to +2.4 points at w0.3, and +5.7
  (bge-m3) or +7.5 (embeddinggemma) in `replace`. With the reranker the best is +0.2, so the
  reranker already recovers what the sparse leg adds.
- Pruning to the top 64 terms per chunk did not change the result (bge-m3 w1.0 with the reranker:
  0.827 either way).

### Long-document slice (directional only)

The eval has no artifacts, so `longdocs.py` adds 8 fictional EN docs: a vendor call transcript, a
sync spec, a postmortem, a research report, a contract summary, workshop notes, an architecture
review and a board update. They hold 63 chunks under a2kay's chunker and context header, plus
31 distractor windows from the anchors. There are 24 queries: 8 needle, 8 paraphrase, 8 RU→EN.
The gold is the chunk holding the fact. There is no reranker or graph; this is chunk-level ranking.

| leg | needle | paraphrase | RU→EN | all | needle chunk in top 10 |
|---|---:|---:|---:|---:|---:|
| BM25 (plain, no stems) | 1.000 | 0.625 | 0.000 | 0.542 | 0.54 |
| bge-m3 sparse | 1.000 | 0.562 | 0.000 | 0.521 | 0.54 |
| bge-m3 dense | 1.000 | 0.877 | 0.929 | 0.935 | 1.00 |
| embeddinggemma dense | 1.000 | 0.923 | 1.000 | **0.974** | 1.00 |
| gemma + BM25 (RRF) | 1.000 | 0.711 | 0.258 | 0.656 | 0.83 |
| gemma + sparse | 1.000 | 0.762 | 0.324 | 0.695 | 0.92 |
| gemma + BM25 + sparse | 1.000 | 0.707 | 0.142 | 0.616 | 0.75 |

- Sparse ties BM25 (0.521 vs 0.542). On this slice it is not a better lexical leg.
- **The slice is too small and too easy to decide anything.** The docs are 1.4-4.3k chars, not
  the 10-60k the frontier doc designed, and dense is near the ceiling. Fusing with any lexical leg
  only lowers it here, which says more about RRF on a 94-chunk corpus than about artifacts. The
  question the frontier doc raised (sparse on MLDR-like long artifacts) is still open. Answering it
  needs real-size artifact anchors in `tests/retrieval_eval`.

### Cost, now judged as a second model beside embeddinggemma

| item | measured | projected to the vault (124,285 chunks, 89.1M chars) |
|---|---|---|
| bge-m3 `pooling=NONE` + per-token sparse extraction | 25.6 chunks/s, 23.0k chars/s (best of 2, 2,000 real chunks) | **+65 min** per full build, on top of embeddinggemma's ~24 min (61.2k chars/s), so ~89 min, ~3.7x |
| the same pass vs bge-m3 CLS only | 25.6 vs 29.9 chunks/s (−14 %; the Python per-token loop, could be vectorized) | — |
| load | 1.7 s (warm page cache) | — |
| memory of the second model | RSS 1.53-1.60 GB, footprint 1.06 GB | +1.1-1.6 GB resident beside embeddinggemma |
| query side | one bge-m3 encode (~8 ms) + SQL `GROUP BY` sum | p50 8 ms (top-64) / 16 ms (all); max 28 / 70 ms |
| terms per chunk | mean 99, median 102, p95 170; 77 % of chunks have > 64 | top-64 keeps 86 % of the weight mass (min 54 %) |
| storage `(token, cid, w)` WITHOUT ROWID, PK (token, cid) | built at 124k by replicating the sample 62x | **141 MB** (top-64, 7.2M postings) / **239 MB** (all, 12.3M) |

The GPU was already ~90 % busy with one process (spike B), so running the second model alongside
does not hide its cost.

---

## Spike B: N separate processes, each with its own llama.cpp context

Set-up: `parallel.py N --model m3|gemma`. It spawns N processes, each with an
`anyembed.LlamaCppEmbedder` exactly as shipped (n_ctx = n_batch = 512, Metal). A barrier holds
them after a warm-up embed, then each embeds a contiguous 1/N slice of the same 2,000 real chunks
in batches of 16 (`EMBED_BATCH`). The chunks were read read-only from the live `search_chunks` and
built into embed text with `embed_text(body, header(...))`; mean 900 chars, 1,332 of them
artifacts. Wall time runs from barrier release to the last process done. During the run, GPU
`Device Utilization %` (ioreg), `ps` RSS and `footprint` were sampled every 0.5 s. Each
configuration ran twice; the table reports the better run.

| model | N | chunks/s (run 1 / run 2) | best | speedup | chars/s | GPU util mean | RSS total | footprint total |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| embeddinggemma | 1 | 64.4 / 68.0 | 68.0 | 1.00 | 61.2k | 87 % | 1.10 GB | 0.88 GB |
| embeddinggemma | 2 | 82.4 / 92.5 | **92.5** | **1.36** | 83.2k | 95 % | 2.07 GB | 1.68 GB |
| embeddinggemma | 3 | 88.6 / 91.1 | 91.1 | 1.34 | 82.0k | 97 % | 3.15 GB | 2.50 GB |
| embeddinggemma | 4 | 83.1 / 89.3 | 89.3 | 1.31 | 80.4k | 96 % | 3.94 GB | 3.31 GB |
| bge-m3 | 1 | 28.9 / 29.9 | 29.9 | 1.00 | 27.0k | 95 % | 1.41 GB | 0.94 GB |
| bge-m3 | 2 | 22.6 / 33.1 | 33.1 | 1.11 | 29.8k | 99 % | 2.72 GB | 1.78 GB |
| bge-m3 | 3 | 28.6 / 32.3 | 32.3 | 1.08 | 29.1k | 99 % | 3.92 GB | 2.63 GB |
| bge-m3 | 4 | 31.6 / 32.4 | 32.4 | 1.08 | 29.2k | 100 % | 4.84 GB | 3.47 GB |

- **Correctness.** For every N, each vector matches its N=1 twin: min cosine 0.999995 (bge-m3) and
  0.999999 (embeddinggemma), with no vector below 0.9999. The bge-m3 N=1 vectors match the live
  index (median 1.00000). The 44 chunks below 0.999 (min 0.9897) are all over 512 tokens (526+;
  54 of the 2,000 are): the live index embedded them whole with the long embedder, this harness
  truncated them.
- **Why the curve is flat.** One process already keeps the GPU 87-95 % busy. A second process
  fills the gaps (Python tokenization, the CPU side of each decode, readback), which matters more
  for the smaller model (embeddinggemma 1.36x, bge-m3 1.11x). From N=3 on there is no further
  gain.
- **Memory per extra process:** about +0.8 GB footprint and +1.0-1.3 GB RSS. The mmapped GGUF
  pages are shared, so RSS over-counts; footprint is the marginal cost.
- **Noise.** The machine was busy (OrbStack, Microsoft Defender). The 1-minute load average before
  the runs ranged from 5.9 to 77; the best-of-two runs saw 7.9-76.8. The bge-m3 N=1 best (29.9 chunks/s) ran at load 76.8, faster than its run at 5.9: the GPU, not the CPU, sets the ceiling. The "idle" GPU samples were
  taken while the workers were loading, so they are not a clean baseline. The two bge-m3 N=2 runs
  differ by 46 % (load 21.7 vs 31.2), so the bge-m3 N≥2 numbers carry about ±15 %. The
  embeddinggemma curve was consistent across both repeats.

**Could a2kay's embed loop use it?** `search_warm` embeds one `EMBED_BATCH` of 16 at a time: it
selects on the event loop, embeds in a thread through one in-process `LlamaCppEmbedder` (under a
lock), and fills under the write guard. Query embeds share that embedder. Using N=2 would mean a
helper process with its own model, fed alternate pending batches. It would return vectors to the
parent's `fill`, and its lifecycle would have to be tied to `serve`. What that buys, on
embeddinggemma:

- Full-vault rebuild: 89.1M chars ÷ 61.2k = ~24 min today, ÷ 83.2k = ~18 min with N=2. That saves
  ~6.5 min, and only on a rebuild (a model or schema change). Steady-state writes embed a few
  chunks, where the second process would sit idle.
- Cost: +0.8-1.1 GB resident for the whole `serve` lifetime, or a cold start of about 1 s each
  time it is spawned on demand; a second Metal context; and process plumbing in a path that is
  simple today.
- Verdict: not worth it for `serve`. If rebuild time ever matters, the cheap form is
  `admin.reindex` spawning a second worker for the duration of the rebuild and nothing else.

## Caveats

- Spike A's quality numbers are deterministic: the bge-m3 `off` arm gave 0.880 on both code paths
  (the one-pass wrapper and the stock embedder). The eval is small (one query moves EN by about
  1 point, a category by 5-10), but the crosslingual loss spans 5 queries.
- The first round of sparse runs overlapped the owner's switch to embeddinggemma in the main
  checkout (`1252254` landed mid-run). Every figure above comes from the rerun on pinned
  `git archive` trees, and the bge-m3 rerun reproduced the first round exactly.
- Spike B's sample truncates chunks over 512 tokens to the short embedder, so all N are the same.
  The shipped long-embedder route is not exercised; it affects 2.7 % of the sample (54 of 2,000).
