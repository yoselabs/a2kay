## 1. The anyembed package

- [x] 1.1 `packages/anyembed/` — pyproject (owns torch/transformers/numpy), README, `src/anyembed/
  {base,local,errors}.py` + `__init__.py`. `LocalEmbedder` (BGE recipe, lazy, offline-default),
  `Embedder` protocol surfacing `(model_id, dim)`, `AnyEmbedError`. No a2kay/a2kit import.
- [x] 1.2 `tests/test_local.py` (state surface + fail-loud-offline, no weight download) +
  `tests/test_anyembed_boundary.py` (AST guard).

## 2. a2kay seam

- [x] 2.1 `services/search/embed.py` — keep `MODEL_NAME`/`EMBED_DIM`/query prefix; construct a
  `LocalEmbedder`; `embed_documents`/`embed_query` translate `AnyEmbedError` → `SearchAssetMissingError`.
  `index.py`/`query.py`/scripts unchanged.

## 3. Workspace wiring

- [x] 3.1 root `pyproject.toml`: add `anyembed` dep + workspace source + testpaths; **remove** the
  direct `torch`/`transformers` deps (embed was their only a2kay user). Makefile typecheck +=
  `packages/anyembed/src`. `policies/data.json`: drop stale `torch` allowlist entry, add `anyembed`.

## 4. Verify

- [x] 4.1 `make check` green — a2kay `test_search_index.py` (real model) is the behavior guard.
- [x] 4.2 `openspec validate extract-anyembed --strict`.
- [x] 4.3 Strategy: mark `anyembed` graduated (packages/) in the design tree + graduation map.
