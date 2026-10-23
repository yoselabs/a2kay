---
id: 0069
title: Rerank in two stages on the CPU — a small cross-encoder scores all, bge re-reads the top 12
statement: A small multilingual cross-encoder (mmarco-mMiniLMv2-L12-H384, int8) scores every head candidate, then bge-reranker-v2-m3 int8 re-reads only the top 12 at 256 tokens; CPU only, no CoreML.
concerns: [search]
status: accepted
decided_by: owner
updated: 2026-10-23
---

# 0069 — Rerank in two stages, on the CPU

## Decision

1. **Keep a reranker.** Without it nDCG@10 falls by about 0.10 (cross-lingual 0.935 to 0.656).
2. **Two stages.** `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (int8, Apache-2.0, 118M
   parameters, 113 MiB) scores every candidate of the head. `bge-reranker-v2-m3` (int8) then
   re-reads only the top 12 of that order, with `max_tokens` 256.
3. **CPU only.** The reranker must run on a GPU-less VPS (Zen 5, 8 cores, AVX512-VNNI). No
   CoreML, no Metal, no CUDA path is part of the decision.
4. **Quality is judged on the real-model eval, latency on a realistic-length bench** (below).

The owner delegated the choice on 2026-10-22 after the rounds in the research note.

## Why

- The shipped single stage (bge int8, 512 tokens, commit d93b33a) took 10 s per query
  on real chunks at 4 threads (16 s at 2). The eval had hidden this: its passages are short.
- No single lever reaches about 2 s without a visible loss. Cutting depth to 6 reaches 2.5 s at
  nDCG@10 0.791 (0.874 at depth 30). bge alone costs about 168 ms per 275-token pair.
- The cascade keeps most of the quality at a fraction of the cost: at 256 tokens, top 12 gives
  nDCG@10 0.856 to 0.858 (R@20 0.951) at 2.1 s (3.2 s at 2 threads), against 0.874 and 10.0 s.
  The decision first used 384 tokens for bge, so as not to cut long chunks the eval could not
  score: 0.858 (R@20 0.951), 3.1 s per realistic find at 4 threads (4.5 s at 2), against 0.874 and
  9.2 s ("Shipped measurement"). Round 5 built the long-passage eval (`--corpus long`, bge pairs of
  a median 257 tokens, half over 256) and measured it: bge at 256 scores nDCG@10 0.8095 against
  0.8100 at 384 and 0.8114 at 512, R@20 equal, and a find takes p50 2.0 s against 2.7 s (p95 2.1 s
  against 3.1 s). 256 is the decision.
- Cutting bge to 256 tokens costs 0.0005 nDCG@10 on the real-length eval (MRR -0.0075; categories
  move both ways by up to 0.04 on 6 to 14 queries); 512 costs 1.1 s at p95 and gains 0.0014.
- Stage 1 alone (0.807) is too weak, and bge on a short head recovers paraphrase and recency.

## Rejected

- **No reranker**: about 0.10 nDCG@10 lower.
- **torch**: replaced by ONNX at identical quality (research note, round 1).
- **fp16, 8 threads, max_tokens as the only lever**: no faster, or too little (round 2).
- **Lower depth alone** (20, 15, 10, 6): quality falls faster than time (round 4).
- **One passage per entity**: 0.865, about 40% faster, still 6 s.
- **jina-reranker-v2 int8**: 2.8 s and 0.848 alone, but CC-BY-NC.
- **gte-multilingual-reranker-base int8**: no faster than bge (11.3 s).
- **A time budget** (cut the batch at about 2 s): 0.804 to 0.825.
- **CoreML on Apple Silicon**: the graph splits into 171 to 172 partitions; slower in every
  configuration (25 s against 7.6 s on CPU for int8/512 batch 1) or killed without a report.

## Consequences

- Latency and ranking claims need the evidence rules in the research note, section "Method
  rules". A ranking change is scored by `evals.retrieval` against its base commit; a latency
  claim comes with the realistic bench and the load average.
- The evidence is in [docs/research/2026-10-rerank-latency.md](../research/2026-10-rerank-latency.md),
  extending [2026-10-rerank-without-torch.md](../research/2026-10-rerank-without-torch.md).
- ADR 0067 stands: the evals, not the gate, hold the real models.

## History

- 2026-10-22: accepted; the owner delegated the choice. Implementation in progress.
- 2026-10-23: bge's `max_tokens` 384 to 256 (a2kay-6x01.42): the real-length retrieval eval measured it within 0.005 nDCG@10 and 0.8 s faster per find (research note, round 5).
