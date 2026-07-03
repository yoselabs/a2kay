## Why

ADR 0023 made a2kay's search self-contained so it can run in an isolated Docker image (the deployable target — a claude.ai-accessible remote MCP server). That image does not exist yet, and the assets it depends on (the embedding model, DuckDB vss/fts extensions, docling models) must be **baked at build** because the container has no network at runtime. Separately, a long-running server must not let its index rot: a2kay's own writes should keep search fresh without a 15-minute full re-embed. This change delivers the **offline image** and the **incremental freshness** that make "deploy it and walk away" true for the agent-edit case.

## What Changes

- **Dockerfile (multi-stage, offline image):** CPU-only torch wheel (a2kay forces CPU anyway, and the GPU build is multi-GB), `uv`-installed deps, and a build-time prefetch that bakes the `bge-small-en-v1.5` weights, the `vss` + `fts` `.duckdb_extension` files, and docling's layout models into the image. `CMD` runs `a2kay serve --transport http --host 0.0.0.0 --port 8000` with the vault as WORKDIR (a2kit already ships the `serve` HTTP transport).
- **Persistent derived data:** the graph/search/audit DuckDBs (under `$A2KIT_CONFIG_HOME`) live on a mounted volume so the index survives restarts; the vault is a separate mounted volume.
- **Incremental per-file search reindex (BREAKING for `SearchStore` API):** `SearchStore.update_file(...)` / `remove_file(...)` re-embed (or drop) just one file's chunks and refresh the FTS index — no full rebuild. `build(...)` remains the cold/full path.
- **Reindex-on-write:** every a2kay write verb (`entity.create/update/delete/move/convert/upload`) incrementally updates the search index for the file(s) it touched, so agent-driven edits never drift. `admin.reindex` / `admin.reconcile` remain the full/drift-catching paths.
- **Offline fail-loud:** the `SearchAssetMissingError` guards (ADR 0023) make the image fail at build-smoke or startup if any baked asset is missing, rather than silently fetching at runtime.
- Out of scope (separate change, open ADRs): claude.ai auth (OAuth/DCR vs token), public ingress (shen/Traefik/Tailscale), multi-tenant provisioning, and the filesystem watcher for out-of-band (Obsidian/git) edits — until that lands, out-of-band drift is caught by `admin.reconcile` (detectable, not silent).

## Capabilities

### New Capabilities
- `offline-deployment`: a2kay runs as a self-contained container — serves MCP over HTTP, all ML/extension assets load offline (baked at build), missing assets fail loud, and derived data persists on a volume.

### Modified Capabilities
- `vault-search`: the search index supports incremental per-file update and stays fresh on a2kay writes (reindex-on-write), in addition to the existing full build on `admin.reindex`.

## Impact

- **Code (new):** `Dockerfile`, `.dockerignore`, a build-time `scripts/prefetch_assets.py` (downloads/bundles model + extensions + docling models), and deploy notes.
- **Code (touched):** `services/search/index.py` (`update_file`/`remove_file` + FTS refresh helper), `routers/entity.py` (wire incremental search update into the 6 write verbs; inject `SearchStore`), `app.py` (pass `search` to `EntityRouter`).
- **Dependencies:** add a CPU-torch install path for the image (no change to the dev dep set); no new Python runtime dep.
- **Performance:** reindex-on-write embeds only the changed file's chunks (~<1s) plus a fast FTS-index refresh; the write path is already O(vault) for the graph, so search adds no new dominant cost. Cold build remains ~15 min for a large vault.
- **Surfaces:** no new verbs; `admin.reindex` unchanged in shape. The container exposes HTTP on 8000 (binding/exposure policy is the deferred change's concern).
- **Verification:** unit tests for `update_file`/`remove_file` (incl. FTS freshness after an edit) and reindex-on-write through `entity.*`; an offline-load smoke (model + extensions) and a Docker build smoke in CI/deploy notes; full suite + a2lint + ty + strict-validate green.
