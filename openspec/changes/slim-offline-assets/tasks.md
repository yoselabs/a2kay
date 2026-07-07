## 1. Slim the build scripts

- [x] 1.1 `scripts/prefetch_assets.py`: `INSTALL vss; INSTALL fts;` → `INSTALL fts;`; update the print
  ("DuckDB extensions: fts") and the module docstring (`vss`/`fts` → `fts`).
- [x] 1.2 `scripts/offline_smoke.py`: update the message ("DuckDB fts loaded offline OK") and the
  docstring (`vss`/`fts` → `fts`). The `_load_extensions` call already loads only `fts` — behavior
  unchanged, message corrected.

## 2. Docs + Dockerfile

- [x] 2.1 `Dockerfile`: the two baked-asset comments `vss/fts` → `fts`.
- [x] 2.2 `docs/deploy.md`: the baked-asset bullet `vss` + `fts` → `fts`.

## 3. Specs

- [x] 3.1 `offline-deployment` MODIFIED — drop `vss` from the required offline assets; add the scenario
  that `vss` is not bundled.
- [x] 3.2 `vault-search` MODIFIED — dense leg = core-function cosine (no HNSW); offline extension = `fts`.

## 4. Verify

- [x] 4.1 `grep -rn vss` over scripts/Dockerfile/docs/specs (non-archived) returns nothing.
- [x] 4.2 `make check` green (runtime unchanged; `test_vss_extension_not_loaded` still passes).
- [x] 4.3 `openspec validate slim-offline-assets --strict`.
