# Embedder speed vs quality (bge-m3, embeddinggemma, granite; PyTorch vs llama.cpp)

Date: 2026-10-05 · Machine: M3 Max, 36 GB · Pipeline: `spike/retrieval-ladder` @ `63699d8`
(bge-reranker-v2-m3 + graph leg, as shipped in find-fuzzy-tier; only the embedder changes).

Question: qmd indexes about 2-3x faster than a2kay. qmd runs embeddinggemma-300M as a GGUF Q8_0
file on llama.cpp with Metal; a2kay runs bge-m3 (568M) through PyTorch. Is the speed gap the
runtime or the model, and what would switching cost in quality?

## Results

Quality: `tests/retrieval_eval` (378 fictional entities, 108 queries, 93 of them English),
nDCG@10. Speed: 512 chunks of 1100 chars, cut from the eval's fictional anchors (English and
Russian), embedded as documents. Each timing is the better of two passes, after a warm-up.

| embedder · runtime | EN | EN mono | overall | RU | paraphrase | multihop | crosslingual | worst EN category vs bge-m3 | tokens/chunk | chunks/s | chars/s | query embed p50 / p95 ms | footprint / RSS MB | full vault, 85M chars | license |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|
| bge-m3 · PyTorch MPS fp16 (shipped quality) | 0.854 | 0.840 | 0.868 | 0.960 | 0.843 | 0.839 | 0.945 | — | 346 | 26.7 (21.1 on the repeat run) | 29.4k | 11.8 / 62 | 4,985 / 1,787 (MPS 2.9 GB) | **48 min** (61) | MIT |
| bge-m3 · GGUF Q8_0, llama.cpp Metal | 0.854 | 0.840 | 0.869 | 0.960 | 0.843 | 0.839 | 0.945 | ±0 (2 queries move ≤0.02) | 346 | 25.0 | 27.5k | 7.6 / 10.4 | 579 / 1,228 | **52 min** | MIT |
| embeddinggemma-300m · PyTorch MPS fp32 | 0.863 | 0.849 | 0.876 | 0.960 | 0.825 | 0.847 | 0.948 | paraphrase −1.8 | 336 | 36.8 | 40.5k | 38.5 / 113 | 5,256 / 672 (MPS 5.0 GB) | **35 min** | Gemma Terms of Use |
| embeddinggemma-300m · PyTorch MPS bf16 | (= fp32; cosine 0.9999) | | | | | | | | 336 | 36.6 | 40.3k | 73.5 / 142 | 4,664 / 801 | 35 min | Gemma Terms of Use |
| embeddinggemma-300m · GGUF Q8_0, llama.cpp Metal | 0.863 | 0.849 | 0.876 | 0.960 | 0.825 | 0.847 | 0.948 | paraphrase −1.8 | 336 | **52.1** | **57.3k** | 6.3 / 7.2 | 707 / 927 | **25 min** | Gemma Terms of Use |
| granite-embedding-311m-multilingual-r2 · PyTorch MPS fp16 | 0.859 | 0.845 | 0.871 | 0.944 | 0.827 | 0.848 | 0.937 | name_script −3.1, keyword −3.0, paraphrase −1.6 | 329 | 36.4 | 40.0k | 10.9 / 42 | 4,423 / 847 | **35 min** | Apache-2.0 |

- "crosslingual" is over all 19 cross-lingual queries; "EN mono" leaves out the 12 English
  questions whose answers are in Russian notes.
- Full-vault time = 85M chars ÷ chars/s. The real vault averages about 685 chars per chunk, not
  1100, so chars/s gives a better estimate than chunks/s. Going by chunks instead (124k chunks ÷
  chunks/s) would make every figure about 1.6x longer (bge-m3: 77 min instead of 48), but the
  ranking stays the same. Throughput also
  depends on tokens per char: the vault's attachment text and its Russian share may tokenize
  differently from the eval's text.
- "footprint" comes from macOS `footprint` and leaves out file-backed mmap pages. llama.cpp
  mmaps the GGUF weights, so for the GGUF rows RSS (which includes the weights) is the fair
  number to compare: about 1.2 GB for bge-m3 GGUF vs about 5 GB for bge-m3 PyTorch.
- End-to-end `find` latency in the eval is 475-620 ms p50 for every candidate. The reranker
  takes almost all of it, so query-embedding time does not show up there.

## How the runs were done

- **Same chunks, same order** for every candidate. Each candidate ran in its own fresh process,
  one at a time; the eval runs never overlapped a timing run. GGUF files: `ggml-org/bge-m3-Q8_0-GGUF`
  and `ggml-org/embeddinggemma-300M-GGUF`, run through llama-cpp-python 0.3.36 built with
  `-DGGML_METAL=on`, in a scratch venv.
- **Parity was checked before benchmarking.** On 30 samples (20 chunks of 1100 chars plus 10
  queries) the GGUF Q8 output was compared with PyTorch fp32 by cosine: bge-m3 min 0.9996,
  embeddinggemma min 0.9997. bge-m3 uses CLS pooling. embeddinggemma uses mean pooling, then
  its 768→3072→768 Dense stack, then normalization. llama.cpp and my PyTorch code are separate
  implementations, and they agree.
- **embeddinggemma prompts** follow the model's documentation: queries get
  `task: search result | query: ` and documents get `title: none | text: `. It does not support
  fp16, so the PyTorch rows use fp32 and bf16.
- **Where the weights came from.** `google/embeddinggemma-300m` is gated (manual Gemma-terms
  acceptance) and there is no HF token on this machine. The PyTorch weights came from
  `unsloth/embeddinggemma-300m` and the GGUF from `ggml-org`, both ungated. The Gemma Terms of
  Use still apply to both.
- **llama.cpp batch size matters.** llama-cpp-python packs several sequences into one unified
  KV cache, and that got slower as the batch grew. bge-m3 GGUF ran at 25.4 / 22.7 / 17.0 / 9.9
  chunks/s at n_batch 512 / 1024 / 2048 / 4096. The rows above use n_batch 512 (about one chunk
  per decode). `llama-server` with 4-16 parallel slots reached 20-23 chunks/s, which is no
  better. The PyTorch rows use padded batches of 32.
- **The machine was busy.** OrbStack, Microsoft Defender and other apps kept the 1-minute load
  average at 5-9 for the whole session, and it never fell below 3. The 1-minute load before
  each timing run: bge-m3 fp16 6.97, bge-m3 GGUF 9.00, gemma bf16 8.93, gemma fp32 5.90, gemma
  GGUF 6.90 (n_batch 512) and 5.34 (n_batch 1024: 52.6 chunks/s, the same), granite 5.31,
  bge-m3 fp16 repeat 5.62. Free memory was low at the
  start (35 of 36 GB in use, 8 GB compressed). bge-m3 fp16 was timed first and again last: 26.7
  vs 21.1 chunks/s, a 21% drift. Read throughput differences under about 20% as noise.
- **Why an earlier ad-hoc run got 44.4 chunks/s for bge-m3 MPS fp16, against 26.7 here.** Its
  text was random words from a small vocabulary, which comes to 219 bge-m3 tokens per chunk
  (measured on 50 samples) against 346 here. 44.4 × 219 ≈ 9,700 tokens/s, close to the 9,244
  tokens/s measured here. The model runs at the same speed; the earlier text simply had fewer
  tokens per chunk. The estimates above use the denser, more realistic text.
- **Quality numbers are deterministic** (both GGUF runs reproduce their PyTorch twins), but the
  eval is small: one query moves EN by about 1 point. embeddinggemma's +0.9 EN comes almost
  entirely from one recency query (r08, +0.91). Without it, embeddinggemma and bge-m3 tie on EN,
  and embeddinggemma loses paraphrase −1.8 (x02 −0.25). It does find more on the first pass:
  English Recall@20 is 0.932 vs 0.910.

## Recommendation

1. Quantization costs nothing: bge-m3 GGUF Q8 on Metal scores the same as PyTorch bge-m3 on
   every metric (EN 0.854, overall 0.869 vs 0.868). It is well within 1 point.
2. The speed gap with qmd comes from the model, not the runtime. bge-m3 GGUF indexes at the same
   speed as PyTorch MPS fp16 (25.0 vs 26.7 chunks/s, about 50 min for the full vault).
   embeddinggemma runs about 2x faster on llama.cpp (52 chunks/s, about 25 min) and about 1.4x
   faster on PyTorch (about 35 min).
3. Under quality first, keep bge-m3. It has no category regression, it is MIT, and the vault
   indexes in about 50 min on MPS or GGUF. The shipped CPU fp32 path (12.7 chunks/s on the
   earlier, lighter text, which is about 4,400 tokens/s) would take about 1.7 h. Moving bge-m3 to GGUF Q8 is still worth it for other reasons: about 1.2 GB
   resident (weights included) instead of about 5 GB, 3 s load instead of 12 s, 8 ms query embeds, and no torch
   needed for embedding.
4. embeddinggemma GGUF is the only candidate that roughly halves indexing time (about 25 min)
   at equal headline quality (EN +0.9). But that gain is one query, paraphrase drops 1.8 points
   (over the ladder's one-point gate), and it comes under the Gemma Terms of Use. Look at it
   again only with a larger eval, not on these numbers.
5. Drop granite-r2. It is no faster than embeddinggemma on PyTorch (about 35 min) and loses
   name_script −3.1 and keyword −3.0.
