## Why

`fix-substrate-bugs` (bug ③) proved the `vss` extension is unused at runtime: vector search ranks by
`array_cosine_similarity` (a core DuckDB function) with no HNSW index, and the runtime `_load_extensions`
now loads only `fts` (guarded by `test_vss_extension_not_loaded`). But the **offline bundle still bakes
and smoke-checks `vss`**: `prefetch_assets.py` runs `INSTALL vss`, `offline_smoke.py` prints "vss + fts
loaded offline OK" (while actually only loading `fts`), and the Dockerfile, `deploy.md`, and two specs
still name `vss` as a required offline asset. It is dead weight — a baked extension nothing loads — and
the smoke message is now a lie. This is the `slim-offline-assets` follow-up logged as `fix-substrate-bugs`
task §5.1.

## What Changes

- **`scripts/prefetch_assets.py`** — install only `fts` (drop `INSTALL vss`); fix the docstring/print.
- **`scripts/offline_smoke.py`** — fix the docstring/message to say `fts` only (the `_load_extensions`
  call already loads just `fts`, so behavior is unchanged — only the message was wrong).
- **`Dockerfile` + `docs/deploy.md`** — update the baked-asset list from `vss/fts` to `fts`.
- **Specs** — `offline-deployment` (drop `vss` from the required offline assets; assert it is *not*
  bundled) and `vault-search` (the dense leg is brute-force `array_cosine_similarity`, not an HNSW
  index; the offline extension is `fts` only) — correcting the pre-existing HNSW/vss language the bug
  fix left behind.

## Capabilities

### Modified Capabilities
- `offline-deployment`: the offline asset set is the embedding model + docling models + the `fts`
  extension; `vss` is neither baked nor required.
- `vault-search`: the self-contained index requirement names the actual mechanism (core-function
  cosine + `fts`), not a persisted HNSW index / `vss`.

## Impact

- **Code**: `scripts/prefetch_assets.py` (behavior: one fewer extension baked); `scripts/offline_smoke.py`
  (docstring/message only). No `src/` change — runtime already dropped `vss`.
- **Tests**: none new. `test_vss_extension_not_loaded` already guards that the runtime never loads
  `vss`; that is the behavioral invariant this change aligns the *build* with.
- **Docs / specs**: Dockerfile, `deploy.md`, `offline-deployment`, `vault-search`.
- **Dependencies**: none.
- **Out of scope**: any runtime search behavior change (unchanged); removing `fts` (it is used).
