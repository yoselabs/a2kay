---
id: 0073
title: Embeddings are persisted, incremental, built newest first in the background, and never starve a find
statement: Vectors persist in the config volume and only changed text is embedded; text search works at once, finds say semantic partial, and a polite pass fills the vault newest first.
concerns: [search, server]
status: accepted
decided_by: owner
updated: 2026-10-27
---

# 0073 — Embeddings are persisted, incremental, built newest first in the background

Decided by: owner, 2026-10-27 ("okay, I guess"; the ONNX int8 switch stays a spike, not decided). Evidence: [docs/research/2026-10-embedding-plan.md](../research/2026-10-embedding-plan.md).

## Context

ADR 0066 puts a2kay in a container on a GPU-less VPS (Ryzen 9 9950X3D, 8 CPUs, AVX512-VNNI, CPU only).
The bead a2kay-6x01.35 priced a first embedding of ~131k chunks at 0.3-1.3 chunks/s, 28-120 h. Measured
on this box (loaded by other agents; load average with every number in the note): that rate is eight
llama.cpp threads on a shared CPU (cpu_util 0.2-0.4); with 4 threads and the CPU free the shipped embedder
does 8.5-8.9 chunks/s, the whole pipeline 2.7 at load 5. A restart and a rebuild already embed nothing new
(0 calls; 50 edited notes embed 50 chunks). A find during the pass took 4-12 s against 0.13 s without it.

## Decision

1. **Embed only what changed; keep the vectors in the config volume.** `search.sqlite` and
   `embed-cache.sqlite` stay in `derived_root` (the `config` volume): a restart and a recreate embed
   nothing, a rebuild reads the cache, an edit embeds the chunks whose text changed. A rewrite of a file
   keeps the vector of every chunk whose header and body did not change: `admin.reindex` and an
   edit leave `semantic` unchanged for the chunks they did not touch, and an ontology or kind change
   (which runs the same reindex) re-embeds only the chunks whose context header it alters. A fill lands
   only on a chunk whose embed text is the one the vector was computed from. Losing
   the volume costs one full pass; that is stated for operators, not engineered around.
   The built marker names the model, dimension, schema version and FTS config, and deliberately not the
   chunking: a change to how notes are cut into chunks takes effect on the next rebuild or reindex and
   embeds only the chunks whose text (header included) changed, never the whole vault, which matters on a
   GPU-less VPS. Only a new model name (or dimension) re-embeds everything. `SCHEMA_VERSION`, which is
   in the marker, is bumped when chunk content or the order columns change: that rebuilds the lexical index but keeps
   the vectors, which come back from the embed cache (version 9 added `recency`). The guard scenario
   `restart_and_edit_embed_only_what_changed.feature` pins it.
2. **Text search first, semantic said honestly.** The lexical index is built before anything is
   embedded and `find` answers from it at once; a page says `semantic: off`, then
   `partial`, and nothing once whole. `/healthz` stays 200 while the pass runs and, with the stage log,
   reports embedded of total, the rate and an estimate.
   Built (a2kay-6x01.35.5): `/healthz` `search.coverage` carries `total`, `embedded`, `pending`, `skipped` (by `embed_skip`),
   `percent`, `pass` (`waiting`, `restoring`, `embedding`, `yielding`, `idle`), `batch_in_flight`, `last_batch_at` and `last_query`
   (`wait_ms`, `run_ms`, `behind_batch`: the embedder runs one call at a time, so a find's query waits for a batch in flight);
   `a2kay status` prints one line of it, and the log says `embedding: n of m` every 60 s and `find: query embedded` per query.
   Built (restore phase): after a rebuild whose embed cache survived, the vectors the cache holds are put back in bulk before the
   polite pass: `RESTORE_SLICE` (1,000) chunks per step, read from the cache in a worker thread (resting between reads), stored in
   one transaction under the write guard, a running find first, the loop yielded between steps; `pass` says `restoring`. A cache hit
   needs no model, so it does not wait out the settle, the batch of 2 or the grace. Chunks the cache lacks fall through to the
   polite pass below. A restore that has put back under 1% of the first 2,000 chunks it looked at stops (a cold or foreign cache: each
   step walks the pending index from its start); a cache row that cannot be read or has another dimension is skipped and counted.
   Measured, 131,558 chunks all cached: the Mac's polite loop took ~9.7 min (~230 chunks/s); the restore 73 s (~1,800 chunks/s) on a free CPU,
   2.3 min with a find every 3 s (this box, 8 CPUs; the old loop ran 122 chunks/s under the same finds).
3. **The first full pass is background work and runs polite.** Batch of 2 (throughput does not depend on
   batch for llama.cpp), embedding threads set to half the CPUs (`n_threads` and `n_threads_batch`; the
   wheel defaults the latter to all of them), and the pass sleeps between batches while a find is in
   flight. A find during the pass costs at most twice a find without it. Chosen defaults: batch 2, a 2 s
   grace after the last find ends before the next batch, and `max(1, cpus // 2)` threads as
   `n_threads`/`n_threads_batch` for both embedders. The cap also applies to query embeddings, the
   stage-2 (long) embedder and `admin reindex`: a cold reindex is slower by design.
4. **Order: newest first within a kind rank, with a per-kind skip list.** The chunks most likely to be
   asked about come first: 25% of the chunks embedded newest-first recover 68% of the semantic lift
   (nDCG@10 0.74 against 0.62 lexical-only and 0.80 whole), the current order does no better than random.
   An owner may list kinds that are never embedded (skipping inbox and journal costs 34% fewer chunks for
   -0.017 nDCG@10 on the eval's mix); the default list is empty.
   Built: a chunk's recency is its note's latest date (the kind's first dated `time` field, else `created`,
   or `updated` when later), else the file's modified time, so a clone's checkout stamp does not flatten the
   order (a date is capped at now: a due date ahead pins nothing) and an edit jumps the queue on the next batch. The skip list is `embed_skip: [kind, ...]` in
   `.a2kay/config.yml`, read at start; a skipped kind stays searchable by words, and its chunks do not hold
   `semantic` at `partial`.
   A skipped kind keeps its cached vectors: the pass that settles the cache counts their texts as used, so
   un-skipping is free. A name in `embed_skip` that is no declared kind is logged once at start.
5. **Embedder: ONNX int8 of the same model, when it holds on the eval.** `embeddinggemma-300m` int8 on
   onnxruntime scores the same (0.7971 against 0.7961 nDCG@10, real rerankers) and runs 1.3x faster in a
   clean microbench and faster through the pipeline in the one run (pipeline figures are noisy), with kernels chosen for AVX512-VNNI at run time and no
   compiler in the image. It is a new model name and one full pass. llama.cpp stays for Metal. Until it
   ships, the GGUF runs at 4 threads.

Expected on the VPS (131k chunks, 4 embedding threads): first useful coverage (newest 25%) in 0.8-1.5 h
with the ONNX embedder (1.1-3.3 h GGUF), full coverage in 3-6 h (4-13 h GGUF), against 28-120 h; a day's
50 changed notes in seconds to two minutes; a 5,000-note import is the same background pass.

## Measured

| | clean | pipeline (load 5-11) |
|---|---|---|
| GGUF Q8_0, 4 threads, chunks/s | 8.5-8.9 | 2.7-11.8 (noise: shared box) |
| GGUF, 8 threads (today) | 1.2-2.3 | 0.2-0.5 under load |
| ONNX int8, 4 threads, chunks/s | 11.3 | 6.1 (one run) |
| 131k chunks, GGUF / ONNX | 4.3 h / 3.2 h | 3.1-13.3 h / 6.0 h |
| nDCG@10 lexical only / GGUF / ONNX (full) | 0.619 / 0.796 / 0.797 | |
| first 25% newest / shipped order (rerank off) | 0.658 / 0.543 | |
| find during the pass, batch 16 x 8 threads / batch 2 x 4 threads | p50 12.1 s / 4.1 s | (idle: 0.13 s) |

## Rejected

- **Prebuilt embeddings shipped with the image or repo**: stale at the first edit and derived from
  private text; the text-hash cache already is the portable form.
- **A faster host, GPU or Mac**: breaks the CPU-only VPS requirement.
- **A smaller model (e5-small int8)**: 9x faster, nDCG@10 -0.10.
- **Most-linked-first order**: no better than random on the eval.
- **Skipping kinds by default**: the right kinds belong to the vault; a setting, not a default.
- **Holding the server until embedded**: lexical alone carries 0.62 and is ready in a minute.

## Consequences

- Eight tickets under a2kay-6x01.35 carry the work: guard scenario, polite pass, order and skip list,
  vectors kept across rewrites, coverage visible, ONNX embedder, an embedding eval, operator docs.
- Contradicts nothing accepted; extends ADR 0060 clause 4 (readiness is said) and ADR 0066 clause 5.
- The measured numbers were taken on a shared box; ticket .7 records them as an eval that refuses runs
  under 0.8 cpu_util.

## History

- 2026-10-25: proposed (a2kay-6x01.35), owner direction of 2026-10-23: embed only what changed, persist
  next to the vault, text search at once, first build in the background, CPU-only VPS target.
- 2026-10-27: clause 1 states that a chunking change re-embeds only changed text (owner), clause 4 states the
  recency key and the `embed_skip` setting (a2kay-6x01.35.3, .35.9).
