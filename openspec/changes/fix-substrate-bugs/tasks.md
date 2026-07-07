## 1. Bug ① — atomic ontology-store write

- [x] 1.1 `tests/core/test_atomic_io.py` — full write; parent-dir creation; atomic overwrite; a
  failed replace leaves the prior file intact with no temp leftover.
- [x] 1.2 `core/atomic_io.py` — `atomic_write_text(path, text)` (tempfile → fsync → `Path.replace`).
- [x] 1.3 `tests/services/test_ontology_store.py` — an interrupted persist (render raises mid-write)
  leaves the previously-persisted `.yml` byte-for-byte intact (RED: current code truncated to `''`).
- [x] 1.4 `ontology_store._persist` renders YAML to a string, then `atomic_write_text`.

## 2. Bug ② — anthropic-api adapter retries

- [x] 2.1 `tests/services/llm/test_adapters.py` — retry network-error→success; 503→success; 401 not
  retried; budget-exhausted raises `retryable=True`; `Retry-After` honored (`_sleep` substituted).
- [x] 2.2 `complete()` retry loop + `_MAX_ATTEMPTS`/`_RETRYABLE_STATUSES={429,500,502,503,504,529}`/
  `_BACKOFF_BASE`/`_sleep`, `_backoff()` honoring `Retry-After`. No new dependency.

## 3. Bug ③ — drop dead HNSW index + experimental persistence

- [x] 3.1 Verified empirically: `array_cosine_similarity` is a **core** DuckDB function (works with
  no `vss` loaded) → the `vss` load is unneeded once the HNSW index is gone.
- [x] 3.2 `tests/services/search/test_search_index.py` — built index has no `hnsw_emb` index; `vss`
  not among loaded extensions (`fts` still is). End-to-end vector search still ranks correctly.
- [x] 3.3 Removed `CREATE INDEX ... USING HNSW`, the `hnsw_enable_experimental_persistence` flag,
  and the now-unneeded `vss` load; corrected the stale HNSW docstrings.

## 4. Full check

- [x] 4.1 `make check` green — 745 passed, 3 skipped (opt-in), lint + typecheck + a2lint clean.

## 5. Follow-up (separate change — not in scope here)

- [ ] 5.1 Offline assets still bake/verify `vss` (`Dockerfile`, `scripts/prefetch_assets.py`,
  `scripts/offline_smoke.py`). Now dead weight (unused baked extension). Drop `vss` from the offline
  bundle + smoke check in a `slim-offline-assets` change (touches the `offline-deployment` spec).
