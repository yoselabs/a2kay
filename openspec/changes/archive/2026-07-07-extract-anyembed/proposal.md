## Why

a2kay's `services/search/embed.py` is the local BGE embedder (transformers/torch): load once, CLS-pool,
L2-normalize, fail loud offline. It is substrate — "produce vectors for this text" — that any app with a
local vector index would want, and the strategy verdicted it **build · reuse** (no library unifies an
in-process local model with the neutral `(model_id, dim)` state surface; litellm is API-only,
sentence-transformers is local-only). The `anyembed` archetype.

## What Changes

- **Add the `anyembed` package** (`packages/anyembed/`) — an `Embedder` protocol, a `LocalEmbedder`
  (the BGE recipe, parameterized by model/dim/query-prefix, lazy + offline-by-default), and its own
  `AnyEmbedError`. It **owns the heavy deps** (`torch`, `transformers`, `numpy`) and has zero a2kit/a2kay
  coupling (AST-guarded). Per the design law it surfaces `(model_id, dim)` — the state boundary — while
  hiding the compute.
- **Shrink a2kay's `embed.py` to a seam** — a2kay keeps the model *choice*
  (`MODEL_NAME`/`EMBED_DIM`/query prefix), constructs a `LocalEmbedder`, and translates `AnyEmbedError`
  → `SearchAssetMissingError`. `index.py`/`query.py` call the same `embed.embed_documents` /
  `embed.embed_query` / `embed.EMBED_DIM` — unchanged.
- **Move the heavy deps off a2kay** — drop a2kay's direct `torch`/`transformers` declarations (embed was
  their only user); `anyembed` declares them.

## Capabilities

### Modified Capabilities
- `vault-search`: the embedding backend moves to the neutral `anyembed` package (owning torch/
  transformers/numpy); a2kay keeps model choice + error translation; the embedder surfaces `(model_id,
  dim)` as the index's rebuild-triggering state.

## Impact

- **Code**: new `packages/anyembed/` (`base`/`local`/`errors`); a2kay `embed.py` shrinks to the seam.
  `index.py`/`query.py`/scripts unchanged (same `embed.*` surface). Behavior-preserving.
- **Tests**: `packages/anyembed/tests/` (state surface + fail-loud offline + no-a2kay guard); a2kay's
  `test_search_index.py` (real model round-trip) is the behavior-preserving regression guard.
- **Deps**: `torch`/`transformers`/`numpy` move to `anyembed`; a2kay drops the direct `torch`/
  `transformers` declarations. Workspace member + `pyproject_upper_bound` allowlist (drop stale `torch`,
  add `anyembed`) + `testpaths` + Makefile typecheck updated.
- **Out of scope**: adding a remote/API embedding backend (the interface allows it; not built here);
  changing the model or dimension.
