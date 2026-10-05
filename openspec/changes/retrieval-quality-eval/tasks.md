## 1. Corpus

- [x] 1.1 `build_eval_vault(root, seed=11)` -> `Corpus`: anchors from `anchors.yml`, seeded filler, `{{key}}` links
- [x] 1.2 English, Russian and mixed notes; names in both scripts; near-duplicate decoys; dated calls, decisions, journals
- [x] 1.3 Filler topics disjoint from anchor topics (`RESERVED` stems), no filler journal on an anchor's date

## 2. Judgments

- [x] 2.1 `queries.yml`: 108 queries in ten categories, grades 0-3 with a reason each
- [x] 2.2 Multi-hop queries state their link walk (`derive`), recomputed by the smoke test

## 3. Runner

- [x] 3.1 One `find(text=...)` per query in-process; nDCG@10, Recall@20, MRR, latency p50/p95
- [x] 3.2 JSON + markdown report: per category, overall, the ten worst queries with what came back
- [x] 3.3 `make eval-retrieval` (warm), outside `make check`

## 4. Gate

- [x] 4.1 `test_smoke.py`: corpus, judgments, metrics, runner on five queries cold
- [x] 4.2 Baseline recorded in `docs/research/retrieval-eval-baseline.md`
- [x] 4.3 `make check` green; `openspec validate retrieval-quality-eval --strict`
