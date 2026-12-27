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

**Follow-up run (same day): the fp32 ONNX export and the uint8 export.** The fp32 ONNX export
of the same model on onnxruntime **is** today's ranking without torch: every score is within
3.3 × 10⁻⁶ of torch's, so every metric is identical (nDCG@10 0.906, same first result on every
query, Spearman 1.000). It is about twice as fast as torch in wall and CPU time, and uses
somewhat less memory (1.87 GB RSS). The model cache stays as large as today (2.29 GB). The same
repository's uint8 export costs what int8 costs and loses less (0.898; Russian 0.971; the same
first result on every query), so it replaces int8 as the fast option. GGUF Q8_0 is no longer the
only lossless option, and the one that runs steadily on a busy CPU is now ONNX fp32.

Recommendation and the owner's choice: §5.

**Adopted (2026-10-21, owner: "Torch swap. Swap it"): option (1), the fp32 ONNX export on
onnxruntime.** `rerank.LocalReranker` runs it, `model_cache.PINNED` pins its three files, and
torch and transformers left a2kay's dependencies with anyembed 0.5.0 (a2kay-d7za): the
runtime site-packages went from 1,245 MB to 460 MB. The rest of this note is the measurement as
it stood before the swap.

**Superseded in part (a2kay-6x01.34): the reranker is now the int8 graph.** a2kay serves
`onnx/model_int8.onnx` (570,727,094 B, sha256 `912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d`,
a single self-contained file, same pinned revision). On the 108-query eval, nDCG@10 is unchanged
at 0.877, p50 goes from 4.7 s to 1.9 s, p95 from 6.4 s to 2.7 s, and the download from 2.2 GB to
545 MiB. `PINNED` holds three files (embedder, int8 graph, tokenizer), and the external-weights
workaround (`beside`) is gone. The fp32 text below is the measurement as it stood, and the
"int8, measured and rejected" line in §5 predates the switch.

## 1. What was measured

- **The pairs are real.** `src/evals/rerank capture` runs the retrieval eval's 108 queries
  (`src/evals/retrieval`: fictional and bilingual, judged 0–3) through `find` and records
  every call `fuzzy.rerank` makes: the question, and the exact passages (context header and
  body) of the top 30 fused entities. 84 queries reach the reranker. The other 24 are answered
  by the exact tiers. That gives 4,199 pairs, about 55 tokens each.
- **Quality is scored on the page.** `src/evals/rerank report` replays `find` with the reranker
  answered from each candidate's scores. The graph boost, the tiers and the paging all run
  as they do in `find`. It reports nDCG@10 and MRR against the judgments, and agreement with
  today's torch scores: the same first result, the overlap of the first 3 and the first 10,
  and the Spearman correlation of each call's scores.
- **The subset.** On this CPU, the 568M-parameter model in fp32 scores about one pair per
  second, so the six bge-reranker-v2-m3 variants were scored on a subset: 36 of the 84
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
| **bge-reranker-v2-m3 ONNX fp32** | onnxruntime + tokenizers | 2,289 MB | **0.906** | 0.873 | 0.974 | 0.936 | 100% | 100% | 100% | 1.000 |
| bge-reranker-v2-m3 ONNX uint8 | onnxruntime + tokenizers | 588 MB | 0.898 | 0.862 | 0.971 | 0.938 | 100% | 94% | 93% | 0.971 |
| bge-reranker-base ONNX int8 (EN/ZH) | onnxruntime + tokenizers | 296 MB | 0.751 | 0.741 | 0.771 | 0.804 | 72% | 61% | 65% | 0.50 |
| jina-reranker-v1-turbo-en ONNX int8 (EN) | onnxruntime + tokenizers | 40 MB | 0.526 | 0.611 | 0.356 | 0.621 | 53% | 47% | 47% | 0.30 |

Across all 108 queries, the two small models score 0.793 (bge-reranker-base) and 0.666 (jina),
against 0.734 with no reranker. Neither is worth adopting. Weights are the files a pull fetches
(model plus tokenizer).

The fp32 and uint8 rows come from the follow-up run, with the same harness and the same 1,812
pairs. Per pair, the fp32 export's score differs from torch's by at most 3.3 × 10⁻⁶ (median
10⁻¹⁰): the export is the same network, and the rows above are equal because the scores are.
int8 and uint8 both differ by up to 0.26 on single pairs (median 6 × 10⁻⁶). The two are the
same repository's two dynamic-quantization modes, made with the same configuration
(`quantize_config.json`: per channel, `reduce_range`, symmetric). uint8 keeps every first
result and the Russian score. int8 does not. The rest of the loss is common to both, and it may
come from `reduce_range` (7-bit weights). That would take a quantization of our own to test,
not a published export, so it was not measured.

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

The follow-up run scored the fp32 and uint8 exports over all 1,812 pairs. It also ran a second
short run of the same 396 pairs, two rounds of torch and the three onnxruntime m3 exports, back to
back, at load 6–13:

| candidate | wall ms/pair, long run (1,812 pairs) | wall ms/pair, short run (rounds 1 / 2) | CPU ms/pair (short run) | peak RSS |
|---|---:|---:|---:|---:|
| torch fp32 (today) | (777, above) | 227 / 421 | 752–1,047 | 2,096 MB |
| **ONNX fp32 (m3)** | 357 (load 15) | 119 / 178 | 427–565 | 1,872–1,893 MB |
| ONNX int8 (m3) | (133, above) | 84 / 86 | 256–274 | 1,344–1,447 MB |
| ONNX uint8 (m3) | 215 (load 6) | 80 / 93 | 251–295 | 1,359–1,457 MB |

ONNX fp32 does the same arithmetic as torch at about half the wall and CPU time. Its peak RSS is
below the 2.27 GB of weights, and below torch's. int8 and uint8 cost the same, about a third of
torch's CPU. Each ran with onnxruntime's default graph optimization (`ORT_ENABLE_ALL`, the most
it applies) and 4 intra-op threads. The thread sweep below was not repeated.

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
| what the ONNX option adds (any of fp32, int8, uint8) | 0 (onnxruntime 1.20.1 is already in the lock, via `magika`; tokenizers 0.23.3 too) |
| `fastembed` on top, if wanted instead of 60 lines of onnxruntime | about 16 (pillow, loguru, mmh3, py-rust-stemmers, requests); not needed |

The image's site-packages go from about 1.23 GB to about 0.45 GB. The model cache (a volume,
not the image, ADR 0066) goes from 2.29 GB of reranker files to 0.59 GB (ONNX int8 or uint8) or
0.64 GB (GGUF Q8_0). With ONNX fp32 it stays at 2.29 GB.

## 5. Recommendation

This note recommended; the owner took (1) (the adopted line at the top).

Updated after the follow-up run. The runtime is the same for both picks below: onnxruntime +
tokenizers, the same repository, the same 60 lines of backend. The choice is which file to pin.

1. **If no loss is acceptable: bge-reranker-v2-m3 ONNX fp32 on onnxruntime.** Its ranking is
   torch's, score for score. It is about twice as fast as torch in wall and CPU time, steady
   under load, and adds no dependency. It drops torch and transformers just as the quantized
   options do. Its cost: the model cache stays at 2.29 GB, and it uses 1.9 GB of RAM. It is the
   lossless option to take over GGUF Q8_0, which is smaller (0.64 GB, 1.05 GB RSS) but slow on a
   busy CPU and reachable only through llama-cpp-python's private attributes (below).
2. **If the container's CPU budget matters more: bge-reranker-v2-m3 ONNX uint8 (not int8).** It
   costs what int8 costs (about a third of torch's CPU, about 4× faster in wall time, 0.59 GB of
   cache) and loses less: −0.008 nDCG@10, −0.003 on Russian, the same first result on all 36
   queries. Its first-10 overlap is 93%. That is within what 36 queries can resolve, but it is a
   loss. **Owner decision needed: (1) or (2).** This note leans to (1) for the homelab, because
   it removes torch at no loss in quality and still halves today's cost. (2) can follow later as
   a one-file change if the CPU cost bites.
3. **GGUF Q8_0 on llama.cpp: lossless, but no longer needed.** Its ranking is the same as
   torch's, it is the smallest in memory (1.05 GB RSS), and it adds nothing. On a free CPU it is
   about three times faster than torch. On a busy CPU it can be slower than torch. One more cost:
   llama-cpp-python 0.3.36 does rank pooling only in its C API. `Llama.embed` cannot be given a
   (query, passage) pair, and it reads `n_embd` floats where rank pooling writes one. So the
   backend drives `Llama._batch` and `Llama._ctx` directly (`src/evals/rerank/backends.py`).
   llama-server's `/rerank` endpoint supports rank pooling properly, but it would be a separate
   process. Worth revisiting only if the 2.29 GB cache of (1) matters, or on Metal (not measured).
4. **Rejected:** ONNX int8 (uint8 is as fast and closer to torch),
   jina-reranker-v1-turbo-en (English-only, worse than no reranker here),
   bge-reranker-base (English and Chinese, −0.155), jina-reranker-v2-base-multilingual
   (CC-BY-NC-4.0: not usable in an Apache-2.0 project).

## 6. What adopting (1) or (2) would change

- **The seam goes to the shelf.** This is the moment `rerank.py` has waited for ("move to the
  shelf as `anyrerank` when a second consumer appears"; CLAUDE.md §3 promotes without one).
  Promote `anyrerank` with a neutral `Reranker` (`score(query, passages) -> list[float]`) and an
  `OnnxReranker` (onnxruntime + tokenizers, pair truncation, batching, `local_files_only`),
  shaped like `anyembed.LlamaCppEmbedder`, with the file to load as a parameter: (1) and (2)
  are the same class. A `LlamaCppReranker` can join it if GGUF (3) is ever chosen.
  a2kay keeps the model choice and `SearchAssetMissingError`, as `embed.py` does.
- **`anyembed` must drop torch from its base dependencies.** `anyembed` 0.4.0 requires
  `torch` and `transformers` for `LocalEmbedder` even when only `[llamacpp]` is used (`uv tree
  --invert --package torch`: a2kay and anyembed). A shelf release that moves them to an extra
  (`anyembed[local]`) is a prerequisite. Removing them from a2kay's `pyproject.toml` alone
  removes nothing.
- **`pyproject.toml`:** remove `torch`, `transformers` and the `pytorch-cpu` index and its
  `[tool.uv.sources]` entry. Add `tokenizers` and `onnxruntime` as direct dependencies (both are
  already locked). The retrieval eval's `LocalEmbedder` candidates (`src/evals/retrieval/embedders.py`)
  then need torch from a venv of their own, as the torch backend here does, or go.
- **`rerank.py`:** `LocalReranker` becomes the shelf's ONNX reranker. The `qwen3-reranker-0.6b`
  entry goes or gets its own ONNX export. MPS/fp16 handling goes.
- **`model_cache.PINNED`:** the six `BAAI/bge-reranker-v2-m3` files (2,293 MB) are replaced by
  `onnx-community/bge-reranker-v2-m3-ONNX` at `6f5ff65298512715a1e669753bc754d2bc8f367b`
  (converted by the onnx-community conversion space; last modified 2025-09-01):
  - `tokenizer.json`: 17,082,900 B, sha256 `8bf8afbfd11306bd872018c53bfdf2e160a56f8edbcf49933324404791c148d3` (both picks)
  - for (1), fp32: `onnx/model.onnx`, 656,891 B, sha256 `faae32b124a9d54afb7e89b5e9896e03c18a9552d56d1d6b273a709a83012486`,
    and its weights `onnx/model.onnx_data`, 2,271,088,656 B, sha256
    `f009aa6c6cf21986fd7e0021fa66b20ccce27abc6900a57c7109c8496811bcbe`. Both files are loaded
    from the same directory: onnxruntime reads the weights file by its name, next to the graph.
  - for (2), uint8: `onnx/model_uint8.onnx`, 570,727,094 B, sha256 `753fd4a83b13c66f06c3cdc8734397399b7301274900f34a36afa68589a4c1f9`
  - (int8, measured and rejected: `onnx/model_int8.onnx`, same size, sha256
    `912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d`; `onnx/model_quantized.onnx` is the same file.)

  For GGUF (3): `gpustack/bge-reranker-v2-m3-GGUF` at `3093af03b1a635e67b084b1d8c03c5f5e020fd05`,
  `bge-reranker-v2-m3-Q8_0.gguf`, 635,676,416 B, sha256
  `a43c7c9b11a4c1517e5bf95151960e1621d1b72f7a493364b01e386cf1aaa1d3` (Apache-2.0).
  The onnx-community repository declares no license on its card or in its tags (checked again
  2026-10-21). The model it converts, `BAAI/bge-reranker-v2-m3@953dc6f6`, is Apache-2.0, which
  allows redistributing a converted copy, and fastembed lists this export as Apache-2.0. A
  conversion carries the base model's licence, so this is very likely fine. Note the gap
  next to the pin.
- **Retrieval eval baseline:** re-record `retrieval-eval-baseline.md` with the new reranker.
  The graph boost (`graph_boost = 0.5`) is added to the sigmoid score, so it depends on the
  model's score scale. The replay above ran with the boost on, so its numbers include any
  shift the quantized scores cause. With fp32 there is none: the scores are torch's.

## 7. Reproduce

`src/evals/rerank/__main__.py` holds the steps and the venvs. `src/evals/rerank/baseline.json` holds
every number above. Models were pulled into a throwaway `HF_HOME`. The pairs file is about
0.9 MB of the eval's fictional text, regenerated by `capture`.

The capture and every replay above ran in a venv with any-markdown 0.3.0, while `uv.lock` pins
0.3.1. Under 0.3.1, 16 of the 36 queries get some passages the capture never recorded. A replay
in a venv synced to the lock reads those pairs as 0.5, and every row's absolute numbers drop
(torch to 0.864). The comparison between rows still holds there: the same pairs are missing for
every candidate, and fp32 still equals torch. To reproduce the table, replay in a venv with
any-markdown 0.3.0, or capture and score again under 0.3.1.

## Rerank latency on long passages (a2kay-6x01.34)

The reranker scores chunks (at most 1,100 characters each, two per entity, 30 entities), never
whole bodies (`fuzzy.rerank`). The eval's passages are short (median 42 tokens, max 122), so the
eval cannot see the cost of a long one. Synthetic bench, int8, 30 fictional passages of ~1,600
tokens, 4 threads: `max_tokens` 2048 66 s and 9.5 GiB peak, 512 10 s and 2.4 GiB. Batches are
now sorted by length and padded to their own longest pair, which cuts mixed-length input by a third
at 2048 and changes no score but int8 rounding.
