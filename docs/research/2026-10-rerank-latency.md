# Rerank latency (2026-10-22)

Extends [2026-10-rerank-without-torch.md](2026-10-rerank-without-torch.md). Decision: ADR 0069.
Question: how does a real `find` rerank in about 2 s on a GPU-less 8-core VPS, without losing the
quality the reranker buys?

**Verdict.** Two stages: `mmarco-mMiniLMv2-L12-H384-v1` int8 scores every head candidate,
`bge-reranker-v2-m3` int8 re-reads the top 12 at 384 tokens. No single lever did it (round 4).

## Method

- **Quality.** The 108-query retrieval eval (`src/evals/retrieval`, fictional, bilingual), real
  models, nDCG@10 overall with paraphrase (para), recency (rec) and cross-lingual (xling)
  slices, and R@20. Always against the base commit.
- **Latency, eval.** p50 and p95 per `find` on the eval run. Its passages are short (median 42
  tokens, p90 76, max 122, 4,211 pairs), so it is blind to passage length (round 3).
- **Latency, realistic bench.** 60 pairs per query (depth 30 times 2 passages): a header plus a
  600 to 1100 character chunk, 10% short, 30% Cyrillic; pair tokens p50 276, p90 376, max 512.
  Milliseconds per query, at 4 and at 2 threads.
- **Boxes.** The devbox (Ryzen 9 9950X3D) ran the eval and the bench. The target is a VPS with
  Zen 5, 8 cores, AVX512-VNNI. The Mac (Apple Silicon) ran a scratch bench and the real-vault
  checks; its load average was 8 to 200 from unrelated apps, so its figures are indicative only.
  Devbox loads are noted where known; the 6-thread row below was taken at load 10.8 and is
  unreliable.
- The raw run directories (about 240 KB each, kept outside the repo) are not committed; the
  numbers are cited here. The Mac checks used the owner's real vault; only timings, loads and
  counts are recorded, as "real-vault query A/B/C".

## Round 0: the reranker's worth

Reranker off: nDCG@10 about 0.10 lower; cross-lingual 0.656 against 0.935 with it.

## Round 1: torch to ONNX fp32

| runtime | nDCG@10 | para | rec | xling | p50 | p95 |
|---|---|---|---|---|---|---|
| torch (before) | same | | | | 7.5 s | 27.2 s |
| ONNX fp32, main cf7c01d | 0.877 | 0.833 | 0.656 | 0.947 | 4.6 s | 6.7 s |
| onnxruntime 1.31 (eace1d4) | 0.877 | | | | 4.5 s | 6.3 s |

Side finding: onnxruntime 1.31 refuses external data outside the graph's folder, and
huggingface_hub stores files apart (bead aqku).

## Round 2: CPU levers on the eval (devbox)

| option | nDCG@10 | para | rec | xling | p50 ms | p95 ms |
|---|---|---|---|---|---|---|
| fp32 baseline (depth 30, max_tokens 2048) | 0.877 | 0.830 | 0.656 | 0.947 | 4688 | 6415 |
| int8 | 0.877 | 0.839 | 0.688 | 0.940 | 1878 | 2683 |
| fp16 | 0.877 | 0.830 | 0.656 | 0.947 | 4793 | 6836 |
| depth 15 | 0.839 | 0.700 | 0.581 | 0.849 | 2245 | 3360 |
| max_tokens 256 | 0.877 | 0.830 | 0.656 | 0.947 | 4194 | 5637 |
| 8 threads | 0.877 | 0.830 | 0.656 | 0.947 | 4014 | 5739 |
| 6 threads (load 10.8, unreliable) | 0.877 | 0.830 | 0.656 | 0.947 | 3200 | 4418 |
| int8 + 8 threads | 0.877 | 0.839 | 0.688 | 0.940 | 1904 | 2795 |
| int8 + 256 tokens | 0.877 | 0.839 | 0.688 | 0.940 | 1808 | 2701 |

Mac scratch bench, 20 pairs from real long bodies, ms per batch (heavily loaded): fp32/2048
about 170000; fp32/512 about 19000; int8/512 about 7500.

CoreML EP split the graph into 171 to 172 partitions and was slower in every configuration
(int8/512 batch 1: 25 s against 7.6 s on CPU; batch 4: 550 to 711 s) or was SIGKILLed with no
crash report. Rejected.

Shipped as d93b33a: int8, max_tokens 512, length-sorted per-batch padding. Eval 0.874 (para
0.841, rec 0.646, xling 0.934), p50 1.27 s, p95 1.63 s. Synthetic 30 passages of about 1,600
tokens: 65.8 to 10.0 s per query. Reranker RSS 9.5 to 10.6 GiB down to 2.4 GiB. Download 2.2 GB
down to 545 MiB. At 2 threads, eval p50 2.07 s, p95 4.34 s.

## Round 3: the mistake and its correction

- After deploy, the Mac's finds took 0.7 to 1.4 s. They were inside the warming window: find
  keeps the fused order while the reranker loads.
- A real reranked find then took 12 to 16 s at load 8 to 9 (real-vault queries A and B). A macOS
  `sample` put the time in int8 GEMM. The server was idle between finds, with flat RSS and no
  background work.
- Root cause of the miss: the eval's passages are short (median 42 tokens), while a real find
  reranks up to 60 pairs of chunks of up to 1,100 characters.
- Lesson: the eval is blind to passage length. Latency needs a realistic-length bench, and
  quality at max_tokens below 512 is unmeasured on long chunks.

## Round 4: levers on the realistic bench, with eval quality

| lever | nDCG@10 | para | rec | xling | R@20 | bench ms, 4 thr | bench ms, 2 thr |
|---|---|---|---|---|---|---|---|
| base (d93b33a) | 0.874 | 0.841 | 0.646 | 0.934 | 0.950 | 10033 | 16161 |
| passages 1 | 0.865 | 0.837 | 0.626 | 0.911 | 0.949 | ~5990 | ~9800 |
| depth 20 | 0.847 | 0.727 | 0.542 | 0.900 | 0.924 | ~7091 | ~10671 |
| depth 15 | 0.834 | 0.693 | 0.544 | 0.848 | 0.896 | ~5990 | ~9800 |
| depth 10 | 0.819 | 0.638 | 0.586 | 0.818 | 0.856 | ~4542 | ~5627 |
| depth 6 | 0.791 | 0.561 | 0.606 | 0.791 | 0.817 | ~2549 | ~3958 |
| max_tokens 256 | 0.874 (eval blind) | | | | | 7842 (60 pairs), 3803 (30) | 11582, 6308 |
| max_tokens 384 | 0.874 (eval blind) | | | | | 9395, 5257 | 14902, 8615 |
| mmarco-mMiniLMv2 int8 alone | 0.807 | 0.575 | 0.529 | 0.884 | 0.929 | 1790 | 2282 |
| jina-reranker-v2 int8, passages 1 (CC-BY-NC: rejected) | 0.848 | 0.732 | 0.559 | 0.911 | 0.950 | 2809 | 3565 |
| gte-multilingual-reranker-base int8 | | | | | | 11275 (no faster) | |
| time budget ~2 s (emulated) | 0.804 to 0.825 | | | | | ~1.7 to 2.5 s | |
| cascade mmarco, bge top 6 | 0.841 | 0.704 | 0.527 | 0.892 | 0.951 | 1238 | 1936 |
| cascade top 8 | 0.851 | 0.747 | 0.543 | 0.913 | 0.951 | 1504 | 2371 |
| cascade top 12 | 0.856 to 0.858 | 0.782 | 0.563 | 0.921 | 0.951 | 2074 | 3159 |
| cascade top 20 (2-passage stage 1) | 0.866 | | | | | 3000 | 4909 |

The cascade rows use 256 tokens on both stages; the decision uses 384 for bge. bge on this CPU
costs about 168 ms per 275-token pair at 4 threads, near int8 throughput, so it cannot reach 2 s
alone without depth-6 quality.

## Method rules learned

- A ranking change needs the real-model eval against its base commit; the fake-model gate is
  blind to quality.
- A latency claim needs the realistic bench plus the load average at measurement.
- The eval's passages are short; never read its latency as a real find's.
- The Mac's figures are under a load average of 8 to 200 from unrelated apps: use them for
  ratios and for spotting a regression, not as targets.

## Caveats

- (Round 5 closed this.) Cascade rows were measured at 256 tokens; the chosen 384 for bge was unmeasured on long chunks
  (the eval cannot see it).
- Quality figures differ by about 0.002 between runs of the same cascade row (0.856 to 0.858).
- The VPS target was not measured directly; devbox 2-thread figures stand in for it.

## Shipped measurement

Measured on the shipped code (devbox, onnxruntime 1.31, int8 graphs; stage 1 mmarco at 256
tokens, stage 2 bge at 384 tokens on the top 12, passages 1).

108-query eval:

| | nDCG@10 | para | rec | xling | R@20 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| two stages (shipped) | 0.858 | 0.782 | 0.563 | 0.936 | 0.951 | 0.903 | 626 | 1014 |
| stage 1 off, passages 2 (the d93b33a path) | 0.874 | 0.841 | 0.646 | 0.934 | 0.950 | 0.915 | 1373 | 2043 |

Realistic bench through the real `fuzzy.rerank` (30 entities, 600-1100-char chunks, 7 queries):

| threads | two stages, median / max | single stage, median / max |
|---|---|---|
| 4 | 3.06 s / 3.35 s | 9.2 s / 9.5 s |
| 2 | 4.49 s / 4.92 s | 14.7 s / 16.1 s |

The 2 s target is not met: bge at 384 tokens costs about 1 s over the round-4 figure at 256
(2.1 s). 384 was chosen over 256 because the eval cannot see what truncating a long chunk costs;
256 is the next lever once a long-passage quality eval exists. Download: + 113 MiB stage-1 graph
and 16 MiB tokenizer (cross-encoder/mmarco-mMiniLMv2-L12-H384-v1 at 1427fd65, Apache-2.0).

## Round 5: real-length eval (2026-10-23, a2kay-6x01.42)

Round 3 found that the eval's passages (median 42 tokens) cannot see what `max_tokens` or the
passage count cost, and round 4 left bge at 256 against 384 unmeasured on long chunks. This round
gives the eval a corpus that can.

**The corpus.** `uv run python -m evals.retrieval --corpus long` (`src/evals/retrieval/longform.py`,
`longform_text.yml`; the old corpus stays the default, `--corpus short`, with its own baseline). The
same 378 entities, keys, refs and 108 judged queries: each entity's text is kept whole as one block
and padded to a real note's length with seeded paragraphs, bullet lists and tables of neutral,
invented text (no word starts with an anchor-topic stem, no date), in the entity's language 80% of
the time. The block sits at a random place in the body, so the answer is not always in the first
chunk. Note size is drawn per entity: 2,400 to 6,000 characters, 10% note-sized (200 to 600), people
and orgs 70% note-sized. Result: 2,484 chunks, 31% Cyrillic by character,
tables and lists throughout. The bge pairs the eval sends (query plus header plus chunk, tokenised
untruncated, 1,924 chunks over 300 characters): p10 134, p50 257, p90 373, max 514 tokens, so half of
the pairs run over 256 and 7% over 384. That matches the realistic bench (p50 276, p90 376, max 512).
Passages handed to bge in the eval run: p10 100, p50 674, p90 1,202 characters.

**The measurement.** Each run is `find` through `GraphRouter.query` and the real `fuzzy.rerank`
(the report counts the pairs each model is handed: 30 to stage 1, 12 to bge, passages 1; 52 to 59
for stage 1 off with passages 2). Devbox, onnxruntime at 4 threads, warm, one run at a time, on
`7e5d7e2` (current main), embeddings the same in every run. The reported p50/p95 is over all 108
queries, of which 25 (the exact-id and quoted-phrase ones, mostly) never reach the reranker (about 2 ms);
"reranked" is the 83 finds that do. The load average is the machine's 1-minute figure when the run
started and when it ended; it includes the run's own threads (a quiet box reads about 0.5 to 1; the
runs waited for it to fall under 3 after another session's CPU stress test ended; a first run taken
under that stress, load 20 to 35, was discarded).

| run | nDCG@10 | R@20 | MRR | p50 ms | p95 ms | reranked p50 / p95 ms | load, start to end |
|---|---|---|---|---|---|---|---|
| main (stage 1 256, bge 384, keep 12) | 0.8100 | 0.9235 | 0.8567 | 2734 | 3118 | 2925 / 3118 | 2.84 to 4.97 |
| bge 256 | 0.8095 | 0.9235 | 0.8492 | 1959 | 2110 | 1993 / 2110 | 2.67 to 5.49 |
| bge 512 | 0.8114 | 0.9235 | 0.8566 | 2803 | 4196 | 3067 / 4196 | 2.57 to 4.91 |
| stage 1 off (bge only, 512, passages 2) | 0.8238 | 0.9204 | 0.8594 | 6946 | 8919 | 7321 / 8919 | 2.97 to 5.78 |
| reranker off | 0.7295 | 0.9173 | 0.7245 | 54 | 70 | | 2.97 to 3.46 |

nDCG@10 by category:

| category (n) | main | bge 256 | bge 512 | stage 1 off | reranker off |
|---|---|---|---|---|---|
| exact_id (10) | 0.897 | 0.898 | 0.897 | 0.890 | 0.911 |
| exact_phrase (10) | 0.880 | 0.880 | 0.880 | 0.880 | 0.880 |
| keyword (12) | 0.869 | 0.866 | 0.869 | 0.867 | 0.871 |
| paraphrase (14) | 0.604 | 0.592 | 0.584 | 0.629 | 0.540 |
| crosslingual (19) | 0.867 | 0.868 | 0.877 | 0.880 | 0.663 |
| name_script (6) | 0.969 | 0.972 | 0.969 | 0.972 | 0.906 |
| fuzzy_decision (11) | 0.701 | 0.741 | 0.721 | 0.726 | 0.655 |
| multihop (8) | 0.817 | 0.806 | 0.819 | 0.850 | 0.510 |
| recency (8) | 0.559 | 0.568 | 0.559 | 0.655 | 0.503 |
| decoy (10) | 0.982 | 0.952 | 0.982 | 0.946 | 0.951 |
| English queries (93) | 0.791 | 0.791 | 0.790 | 0.804 | 0.705 |
| Russian queries (15) | 0.928 | 0.927 | 0.942 | 0.945 | 0.881 |

Readings:

- **The long corpus is harder and slower, as expected.** The two-stage cascade scores 0.810 on it
  against 0.858 on the short one, and a find takes 2.7 s p50 (3.1 s p95), where the short corpus
  said 0.6 s and 1.0 s. The 2.7 s agrees with the realistic bench's 3.1 s per find at 4 threads. The
  single stage (the d93b33a path) takes 6.9 s p50, 8.9 s p95 here.
- **bge at 256 tokens is within noise of 384 on quality: nDCG@10 0.8095 against 0.8100 (-0.0005,
  limit 0.005), R@20 equal.** MRR moves -0.0075 (0.849 against 0.857); the category swings are
  +0.040 fuzzy_decision, -0.030 decoy, -0.012 paraphrase, -0.011 multihop, +0.009 recency, each on
  6 to 14 queries, so one or two queries rank differently; the sums cancel. It saves about 0.8 s
  p50 (2.73 to 1.96 s) and 1.0 s p95 (3.12 to 2.11 s) per find.
- **512 buys nothing:** +0.0014 nDCG@10, MRR equal, and a find only 0.07 s slower at p50 but 1.1 s
  at p95 (the few pairs over 384 tokens dominate a batch). 384 is not worth its cost either.
- **The single stage is still better by 0.014** (0.8238), mostly recency (+0.09), paraphrase
  (+0.025) and multihop (+0.03), all on 8 to 14 queries, for 2.5 times the time (7.3 s on a
  reranked find). The cascade's loss is what round 4 measured, now confirmed on long chunks.
- **The reranker is worth 0.081 nDCG@10** here (0.7295 to 0.810; cross-lingual 0.663 to 0.867,
  multihop 0.510 to 0.817), and costs 2.0 s of a find at bge 256.
- Per-category figures are single runs on 6 to 19 queries: read them for direction, not for a
  decision. The run is deterministic, so a rerun gives the same scores; latency moves a few percent.

**Method change.** A reranker or `max_tokens` claim is now scored on `--corpus long` against
`baseline-long.json` (the short corpus keeps its baseline and stays blind to length). Latency
claims can read p50 and p95 off the same run, with the pairs per find in the report.

**Result.** bge at 256 shipped (`rerank.py`, test updated); ADR 0069 amended. The 2 s target is met
at p50 on the devbox at 4 threads (1.96 s, p95 2.1 s); the VPS (Zen 5, 8 cores) is not measured.
