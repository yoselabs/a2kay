# Rerank without torch (2026-10-21)

Trigger: bead `a2kay-d7za`. ADR 0066 ships a2kay as a container. torch and transformers are in
its dependencies for one reason: the related tier's cross-encoder, `bge-reranker-v2-m3`, which
`rerank.LocalReranker` loads as a transformers sequence classifier (2.27 GB of fp32 weights).
The embedder already runs on llama.cpp without torch.

Question: can the same ranking come from a runtime without torch, and at what cost in quality,
latency, memory and size?

**Verdict.** Two candidates hold today's quality: **bge-reranker-v2-m3 as GGUF Q8_0 on
llama.cpp**, which matches it (nDCG@10 0.907 against 0.906, same first result on every query),
and **the same model as ONNX int8 on onnxruntime**, which loses a little (0.893; Russian 0.958
against 0.974). Both remove torch and transformers (781 MB of the image's 1,233 MB of
site-packages) and add nothing: llama-cpp-python is already there for the embedder, and
onnxruntime is already there for `magika`. On a CPU, ONNX int8 is the faster and steadier of
the two (80–120 ms per pair, about the same at any load). llama.cpp is fast when the CPU is
free and slow when it is not: on this shared box it ran 1.5–7 times slower than ONNX, and one
reranker call took 12 minutes. The two small English models are not options. jina-reranker-v1-turbo-en
ranks worse than no reranker at all, and bge-reranker-base loses 0.155.

Recommendation and the owner's choice: §5.

## 1. What was measured

- **The pairs are real.** `evals/rerank capture` runs the retrieval eval's 108 queries
  (`evals/retrieval`: fictional and bilingual, judged 0–3) through `find` and records
  every call `fuzzy.rerank` makes: the question, and the exact passages (context header and
  body) of the top 30 fused entities. 84 queries reach the reranker. The other 24 are answered
  by the exact tiers. That gives 4,199 pairs, about 55 tokens each.
- **Quality is scored on the page.** `evals/rerank report` replays `find` with the reranker
  answered from each candidate's scores. The graph boost, the tiers and the paging all run
  as they do in `find`. It reports nDCG@10 and MRR against the judgments, and agreement with
  today's torch scores: the same first result, the overlap of the first 3 and the first 10,
  and the Spearman correlation of each call's scores.
- **The subset.** On this CPU, the 568M-parameter model in fp32 scores about one pair per
  second, so the four bge-reranker-v2-m3 variants were scored on a subset: 36 of the 84
  queries (all 12 Russian ones and every third of the others, 1,812 pairs). The two small
  models were scored on all 84 queries. The quality table compares every candidate on the 36.
- **Recipe held fixed.** Every backend builds the pair as `LocalReranker` does (`<s> q
  </s></s> p </s>`, only the passage is cut, at 2,048 tokens; bge-reranker-base is cut at its
  512), in batches of 16, and takes the sigmoid of the logit. The GGUF pair tokens were checked
  against the HF tokenizer's, token for token.
- **CPU only, 4 threads each, one process at a time.** The box is shared: its 1-minute load
  average ran from 7 to 55 during the runs (other agents' test suites). Latency is therefore
  reported as wall time *and* CPU time per pair, and §3 has a second, shorter run taken while
  the box was quieter. The quality numbers are deterministic. The latency numbers are not.
- **Size** is `du` of site-packages after `uv sync --locked --no-dev --no-install-project`
  (the image's dependency layer) into a throwaway venv, and of single-package venvs.

## 2. Quality (36 queries that reach the reranker; 24 EN, 12 RU)

| candidate | runtime | weights | nDCG@10 | EN | RU | MRR | same first result | first-3 overlap | first-10 overlap | score Spearman |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| no reranker (fused order) | — | — | 0.701 | 0.661 | 0.782 | | | | | |
| **bge-reranker-v2-m3 fp32 (today)** | torch + transformers | 2,293 MB | **0.906** | 0.873 | 0.974 | 0.936 | — | — | — | — |
| bge-reranker-v2-m3 GGUF Q8_0 | llama-cpp-python | 636 MB | **0.907** | 0.874 | 0.973 | 0.936 | 100% | 100% | 99% | 0.997 |
| bge-reranker-v2-m3 GGUF Q4_K_M | llama-cpp-python | 438 MB | 0.902 | 0.867 | 0.972 | 0.940 | 94% | 89% | 89% | 0.947 |
| bge-reranker-v2-m3 ONNX int8 | onnxruntime + tokenizers | 588 MB | 0.893 | 0.860 | 0.958 | 0.938 | 89% | 93% | 94% | 0.971 |
| bge-reranker-base ONNX int8 (EN/ZH) | onnxruntime + tokenizers | 296 MB | 0.751 | 0.741 | 0.771 | 0.804 | 72% | 61% | 65% | 0.50 |
| jina-reranker-v1-turbo-en ONNX int8 (EN) | onnxruntime + tokenizers | 40 MB | 0.526 | 0.611 | 0.356 | 0.621 | 53% | 47% | 47% | 0.30 |

Across all 108 queries, the two small models score 0.793 (bge-reranker-base) and 0.666 (jina),
against 0.734 with no reranker. Neither is worth adopting. Weights are the files a pull fetches
(model plus tokenizer).

## 3. Cost per pair (CPU, 4 threads)

| candidate | wall ms/pair, long run (1,812 or 4,199 pairs, load 9–44) | wall ms/pair, short run (396 pairs, load 9–14) | CPU ms/pair | peak RSS |
|---|---:|---:|---:|---:|
| torch fp32 (today) | 777 | 435 / 594 | 850–885 | 2,161 MB |
| GGUF Q8_0 | 1,186 (one call: 12 min) | 158 / 1,061 | 466–1,700 | 1,050 MB |
| GGUF Q4_K_M | 63 (load 9) | 95 / 711 | 240–1,220 | 995 MB |
| ONNX int8 (m3) | 133 | 80 / 85 | 227 | 1,350–1,450 MB |
| ONNX int8 bge-reranker-base | 286 | 16 / 35 | 57–127 | 889 MB |
| ONNX int8 jina-turbo | 62 | 8.5 / 18 | 26–56 | 337 MB |

The short run went through every candidate twice, back to back. The two numbers are rounds 1
and 2. The machine's load rose between them, from about 7 to about 15.

**llama.cpp is slow when the CPU is busy.** On a free CPU it is fast. When other processes are
using the CPU, it slows down 3–7 times and its CPU time grows with its wall time. That pattern
fits worker threads that busy-wait at each synchronisation point. onnxruntime's time hardly
moved at the same load. A thread sweep over 4 calls (189 pairs), at load 8–20:

| threads | GGUF Q8_0 wall / CPU ms | ONNX int8 wall / CPU ms |
|---:|---:|---:|
| 4 | 245 / 622 | 120 / 241 |
| 2 | 783 / 610 | 96 / 137 |
| 1 | 371 / 280 | 165 / 122 |

Even at one thread, GGUF Q8_0 costs over twice the CPU per pair of ONNX int8. A `find` reranks
about 50 pairs. At today's 777 ms per pair under load, the reranker alone takes about 40 s of
CPU per query. ONNX int8 takes about 11 s, and about 4–6 s of wall time on 4 threads. This is
the cost the homelab container pays on every text `find`.

## 4. Size

| | MB |
|---|---:|
| image dependency layer today (site-packages, Linux, CPU torch) | 1,233 |
| of which torch (711) + transformers (56) + networkx + safetensors + functorch/torchgen: needed only by the reranker and `anyembed`'s base dependencies | **781** |
| sympy + mpmath | stay: onnxruntime (via `magika`) needs them |
| tokenizers | 12: stays for ONNX (a direct dependency then); goes with GGUF |
| what the GGUF option adds | 0 (llama-cpp-python 0.3.36 is already in the lock) |
| what the ONNX option adds | 0 (onnxruntime 1.20.1 is already in the lock, via `magika`) |
| `fastembed` on top, if wanted instead of 60 lines of onnxruntime | about 16 (pillow, loguru, mmh3, py-rust-stemmers, requests); not needed |

The image's site-packages go from about 1.23 GB to about 0.45 GB. The model cache (a volume,
not the image, ADR 0066) goes from 2.29 GB of reranker files to 0.59 GB (ONNX int8) or 0.64 GB
(GGUF Q8_0).

## 5. Recommendation

This note recommends; it changes nothing. a2kay's default stays `bge-reranker-v2-m3` on
transformers on main.

1. **For the container, which runs on a CPU: bge-reranker-v2-m3 ONNX int8 on onnxruntime.** It
   is the fastest and steadiest of the faithful candidates, the cheapest in CPU (about a quarter
   of torch's), and needs no new dependency. Its cost is a small quality loss on this eval
   (−0.013 nDCG@10 overall, −0.016 on Russian, a different first result on 4 of 36 queries).
   That is within what 36 queries can resolve, but it is a loss. The bead's acceptance asks
   the owner to accept it. **Owner decision needed.**
2. **If no loss is acceptable: GGUF Q8_0 on llama.cpp.** Its ranking is the same as torch's, it
   is the smallest in memory (1.05 GB RSS), and it adds nothing. On a free CPU it is about three
   times faster than torch. On a busy CPU it can be slower than torch, so the homelab would
   need the reranker given its own cores, or few threads. On Metal (the owner's laptop) this
   problem should not appear (not measured here). One more cost: llama-cpp-python 0.3.36 does
   rank pooling only in its C API. `Llama.embed` cannot be given a (query, passage) pair, and it
   reads `n_embd` floats where rank pooling writes one. So the backend drives `Llama._batch` and
   `Llama._ctx` directly (`evals/rerank/backends.py`). That use of private attributes belongs in
   a shelf piece with a pinned llama-cpp-python, not in a2kay. llama-server's `/rerank` endpoint
   supports rank pooling properly, but it would be a separate process.
3. **Not measured, and worth one run if the loss in (1) is refused:** the fp32 ONNX export
   (`onnx-community/bge-reranker-v2-m3-ONNX`, `onnx/model.onnx` + `model.onnx_data`, 2.27 GB).
   It should give torch's ranking without torch, with the model cache as large as today.
4. **Rejected:** jina-reranker-v1-turbo-en (English-only, worse than no reranker here),
   bge-reranker-base (English and Chinese, −0.155), jina-reranker-v2-base-multilingual
   (CC-BY-NC-4.0: not usable in an Apache-2.0 project).

## 6. What adopting (1) would change

- **The seam goes to the shelf.** This is the moment `rerank.py` has waited for ("move to the
  shelf as `anyrerank` when a second consumer appears"; CLAUDE.md §3 promotes without one).
  Promote `anyrerank` with a neutral `Reranker` (`score(query, passages) -> list[float]`) and an
  `OnnxReranker` (onnxruntime + tokenizers, pair truncation, batching, `local_files_only`),
  shaped like `anyembed.LlamaCppEmbedder`. A `LlamaCppReranker` can join it if (2) is chosen.
  a2kay keeps the model choice and `SearchAssetMissingError`, as `embed.py` does.
- **`anyembed` must drop torch from its base dependencies.** `anyembed` 0.4.0 requires
  `torch` and `transformers` for `LocalEmbedder` even when only `[llamacpp]` is used (`uv tree
  --invert --package torch`: a2kay and anyembed). A shelf release that moves them to an extra
  (`anyembed[local]`) is a prerequisite. Removing them from a2kay's `pyproject.toml` alone
  removes nothing.
- **`pyproject.toml`:** remove `torch`, `transformers` and the `pytorch-cpu` index and its
  `[tool.uv.sources]` entry. Add `tokenizers` and `onnxruntime` as direct dependencies (both are
  already locked). The retrieval eval's `LocalEmbedder` candidates (`evals/retrieval/embedders.py`)
  then need torch from a venv of their own, as the torch backend here does, or go.
- **`rerank.py`:** `LocalReranker` becomes the shelf's ONNX reranker. The `qwen3-reranker-0.6b`
  entry goes or gets its own ONNX export. MPS/fp16 handling goes.
- **`model_cache.PINNED`:** the six `BAAI/bge-reranker-v2-m3` files (2,293 MB) are replaced by
  `onnx-community/bge-reranker-v2-m3-ONNX` at `6f5ff65298512715a1e669753bc754d2bc8f367b`:
  - `onnx/model_int8.onnx`: 570,727,094 B, sha256 `912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d`
  - `tokenizer.json`: 17,082,900 B, sha256 `8bf8afbfd11306bd872018c53bfdf2e160a56f8edbcf49933324404791c148d3`

  For (2): `gpustack/bge-reranker-v2-m3-GGUF` at `3093af03b1a635e67b084b1d8c03c5f5e020fd05`,
  `bge-reranker-v2-m3-Q8_0.gguf`, 635,676,416 B, sha256
  `a43c7c9b11a4c1517e5bf95151960e1621d1b72f7a493364b01e386cf1aaa1d3` (Apache-2.0).
  The onnx-community repository declares no license on its card. The model it converts is
  Apache-2.0, and fastembed lists this export as Apache-2.0. Check that before pinning it.
- **Retrieval eval baseline:** re-record `retrieval-eval-baseline.md` with the new reranker.
  The graph boost (`graph_boost = 0.5`) is added to the sigmoid score, so it depends on the
  model's score scale. The replay above ran with the boost on, so its numbers include any
  shift the int8 scores cause.

## 7. Reproduce

`evals/rerank/__main__.py` holds the steps and the venvs. `evals/rerank/baseline.json` holds
every number above. Models were pulled into a throwaway `HF_HOME`. The pairs file is about
0.9 MB of the eval's fictional text, regenerated by `capture`.
