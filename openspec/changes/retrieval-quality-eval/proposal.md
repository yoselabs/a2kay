## Why

The cold-vault benchmark (`tests/contracts/`) asserts exact answers: a question passes or
fails. It cannot say whether a retrieval change made ranking *better* — whether the right
note moved from rank 9 to rank 2, whether a Russian note is now found by an English query.
The planned upgrades (multilingual embeddings, a reranker, query rewriting, contextual or
entity-aware chunks, learned sparse retrieval, graph expansion) each claim to improve
ranking, and none can be shown to without a graded benchmark and a recorded baseline.

## What Changes

- `tests/retrieval_eval/`: a seeded, fictional, bilingual eval vault —
  `anchors.yml` (98 hand-written entities across project, research, claim, decision,
  call, journal, capture, person and company; English, Russian and mixed-language notes,
  names in both scripts, links between entities, near-duplicate decoys) plus seeded
  filler (`filler.py`, `filler_topics.yml`) on topics no query asks about: 378 entities.
- `tests/retrieval_eval/queries.yml`: 108 queries in ten categories (exact id, exact
  phrase, keyword, paraphrase, cross-lingual, name in the other script, "what did we
  decide", multi-hop, recency, decoy), each with graded judgments 0-3 and a reason.
- `tests/retrieval_eval/runner.py`: runs each query through the `find` verb in-process
  (`GraphRouter.query(text=...)`), computes nDCG@10, Recall@20 and MRR per query and per
  category with latency p50/p95, and writes a JSON and a markdown report.
- `just eval-retrieval` runs it warm (every chunk embedded, ~1 min). Not in `just check`.
- `tests/retrieval_eval/test_smoke.py` (in `just check`, cold, seconds): the corpus is
  deterministic and sized, filler never holds an anchor topic, every judgment resolves,
  multi-hop answer sets equal the link walk they name, the metrics are right, and the
  runner runs five queries.
- `docs/research/retrieval-eval-baseline.md` (+ `.json`): the numbers on main today.

## Capabilities

### New Capabilities

### Modified Capabilities

None. The change adds a test fixture, a benchmark runner and a report; no runtime
behaviour moves. Marked `skip_specs` in `.openspec.yaml`.

## Impact

- New: `tests/retrieval_eval/`, `docs/research/retrieval-eval-baseline.{md,json}`.
- Changed: `justfile` (`eval-retrieval`), `.gitignore` (`.eval/`).
- A retrieval change reports its delta against the baseline by re-running
  `just eval-retrieval`; a change to the corpus or judgments re-records the baseline.
