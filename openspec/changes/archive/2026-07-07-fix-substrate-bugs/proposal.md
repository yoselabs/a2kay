## Why

The micro-software audit (change `add-micro-software-strategy`) surfaced three latent correctness
bugs, all confirmed against current code. They are independent, small, and carry data-loss or
reliability risk, so they land first — before any extraction — as a minimal correctness sweep with
no new packages.

1. **`ontology_store._persist` writes non-atomically** (`open("w")` + `_YAML.dump`) even though the
   store is the single writer to the ontology dir. A crash mid-write leaves a truncated / corrupt
   `.yml` type definition — silent schema loss.
2. **The `anthropic-api` adapter never retries.** `complete()` classifies errors as `retryable`
   (network errors, HTTP ≥ 500) but no caller retries, so a transient overload/5xx fails hard.
3. **The search index builds a persisted HNSW index that no query uses.** `vec()` ranks by
   `array_cosine_similarity ... ORDER BY DESC`, which DuckDB's HNSW cannot accelerate (it needs
   distance-ascending), so the `CREATE INDEX ... USING HNSW` is dead weight — and it forces
   `hnsw_enable_experimental_persistence=true`, which the DuckDB docs warn can corrupt the index on
   unclean shutdown. Cost paid, benefit zero.

## What Changes

- **Bug ①** — `ontology_store._persist` writes atomically (temp file in the same dir → fsync →
  `os.replace`). Introduces a small internal `core/atomic_io.atomic_write_text` primitive (born-now
  per the shelf; **not** a package). `frontmatter_io` consolidation onto it is deferred to
  `extract-mdfile`.
- **Bug ②** — the `anthropic-api` adapter retries transient failures (network + HTTP 429/5xx) with
  bounded exponential backoff (honoring `Retry-After` when present), raising only after the budget
  is exhausted. Non-retryable failures (auth, malformed response) are not retried. No new
  dependency (still `httpx`); the official-SDK adoption stays deferred to `anyllm`.
- **Bug ③** — drop the unused `CREATE INDEX ... USING HNSW` and the
  `hnsw_enable_experimental_persistence` flag. Vector search keeps its correct brute-force cosine
  scan (sub-ms at personal-KB scale). If `array_cosine_similarity` is confirmed a core DuckDB
  function, also drop the now-unnecessary `vss` extension load (one fewer offline asset); otherwise
  keep the load and only drop the index + flag.

## Capabilities

### Modified Capabilities
- `ontology-engine`: type-definition writes are now crash-safe (atomic).
- `llm-adapter`: the per-token API adapter now retries transient failures with bounded backoff.
- `vault-search`: vector search no longer creates or depends on a persisted HNSW index and does not
  enable DuckDB's experimental HNSW persistence.

## Impact

- **Code**: `services/ontology_store.py` (`_persist`), new `core/atomic_io.py`;
  `services/llm/anthropic_api.py` (retry loop + backoff constants);
  `services/search/index.py` (remove HNSW index + persistence flag; maybe drop `vss` load).
- **Tests**: `tests/services/test_ontology_store.py` (atomic write / crash leaves prior intact),
  new `tests/core/test_atomic_io.py`, `tests/services/llm/test_adapters.py` (retry-then-succeed;
  no-retry on auth; budget-exhausted raises), `tests/services/search/test_search_index.py` (built
  index has no HNSW; vector search returns ranked results; persistence flag not set).
- **Dependencies**: none added.
- **Sequencing**: independent; lands before any extraction. Does not touch `add-feedback-loop` or
  `add-micro-software-strategy`.
- **Out of scope (non-goals)**: no `mdfile` / `anyllm` / `vectorstore` extraction; no official
  `anthropic` SDK adoption; no `packages/` workspace; no change to embedding or fusion logic.
