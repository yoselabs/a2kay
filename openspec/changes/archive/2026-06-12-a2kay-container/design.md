## Context

a2kay deploys as an isolated container serving a remote MCP. a2kit already provides the transport (`a2kay serve --transport http --host 0.0.0.0 --port 8000`), so this change is the **image** plus the **freshness** model, not new serving code. Findings:

- Every `entity.*` write verb already calls `_reindex()` = a full `index_vault` (graph). The graph never drifts on agent writes; it just pays O(vault) per write (the entity docstring flags incremental graph indexing as backlog).
- Search **cannot** copy that — a full re-embed per write is ~15 min. So search needs **incremental per-file** update.
- DuckDB's `fts` is a **static** index: it does not auto-update on INSERT/DELETE; `create_fts_index(..., overwrite=1)` must re-run after row changes. HNSW (`vss`) *does* accept incremental insert/delete.
- a2kay already owns drift detection: content-hash `if_version` + the reconciler (ADR 0020/0022). Out-of-band drift is detectable, not silent.

## Goals / Non-Goals

**Goals:**
- A runnable, fully offline image: serves HTTP MCP, all assets baked, fails loud if one is missing.
- Derived data persists on a volume; vault is mounted.
- Agent writes keep the search index fresh incrementally (no full re-embed, no drift for a2kay's own writes).

**Non-Goals (separate change / open ADRs):**
- claude.ai auth (OAuth/DCR vs token), public ingress, multi-tenant provisioning.
- Filesystem watcher for out-of-band (Obsidian/git) edits — `admin.reconcile` covers that gap meanwhile.
- Incremental *graph* indexing (graph keeps its full-reindex-on-write; only search goes incremental here).

## Decisions

### D1 — Multi-stage offline image; bake every ML/extension asset at build

`python:3.12-slim` base, `uv` for deps, **CPU-only torch** (`--index-url .../cpu`) since a2kay forces CPU accelerators and the GPU wheel is multi-GB. A build stage runs `scripts/prefetch_assets.py` to populate:
- the HF cache with `bge-small-en-v1.5` (embedding) and docling's layout models,
- the DuckDB extension dir with `vss` + `fts` `.duckdb_extension`.

Runtime stage sets `HF_HUB_OFFLINE=1` / `TRANSFORMERS_OFFLINE=1` (embed.py already does this defensively) and copies the baked caches. `CMD ["a2kay","serve","--transport","http","--host","0.0.0.0","--port","8000"]`; `WORKDIR` is the mounted vault.

- *Why bake, not lazy-download:* the container is network-isolated at runtime; ADR 0023's fail-loud guards turn a missing bake into a build-smoke failure, not a silent runtime stall.

### D2 — Volumes: vault (mounted) + derived data (persistent)

Vault mounts at `WORKDIR`; derived data (`$A2KIT_CONFIG_HOME/a2kay/<instance>/` — graph/search/audit DuckDBs) mounts as a **named volume** so the index survives restarts (user-chosen: persistent + reindex-on-demand). First run lazily builds search on first query; an operator can warm it with `a2kay admin reindex`.

### D3 — Incremental search: `update_file` / `remove_file` + FTS refresh

```
SearchStore.update_file(vault, rel, schemas):   # one file changed
    DELETE rows WHERE file = rel
    re-read + chunk + embed that file → INSERT   # HNSW absorbs inserts
    _refresh_fts()                               # create_fts_index(overwrite=1)

SearchStore.remove_file(rel):                    # file deleted/moved away
    DELETE rows WHERE file = rel
    _refresh_fts()
```

HNSW updates incrementally on insert/delete; the FTS index is rebuilt each call (cheap — tokenize-only, no embedding, O(vault) but no IO/ML). The per-write cost is dominated by embedding the *changed file's* chunks (~<1s), which is far below the graph's existing O(vault) reindex on the same write.

- *Why rebuild FTS rather than leave it stale:* keeping the lex leg fresh per write is the point ("no drift on a2kay writes"); FTS rebuild is the cheap part. If profiling later shows FTS rebuild dominating on huge vaults, batch it (rebuild once per request, not per touched file) — not needed for v0.1.

### D4 — Reindex-on-write wiring in the entity verbs

`EntityRouter` gets a `SearchStore`. After each write's existing `_reindex()` (graph), call the matching search update with the **known** path(s):

| verb | search call |
|---|---|
| create / update | `update_file(new_rel)` |
| delete | `remove_file(rel)` |
| move / convert | `remove_file(old_rel)` + `update_file(new_rel)` |
| upload | `update_file(rel)` for the affected entity md |

The verbs already know their paths, so no path-diffing is needed. `SearchStore` is optional on `EntityRouter` (defaults `None`) so existing tests that construct it without search keep working; when `None`, writes simply skip the search update (graph still reindexes).

- *Why per-verb, not inside `_reindex()`:* `_reindex()` has no path argument; the verbs do. Threading the path through is cleaner than hash-diffing in search.

## Risks / Trade-offs

- **[Image size — torch + models]** → CPU torch wheel + slim base + multi-stage keep it as small as a torch image gets; document the expected size. Layer the baked caches so they cache well.
- **[FTS rebuild per write on a huge vault]** → tokenize-only, no embed; acceptable given the graph's existing O(vault) per-write cost. Batch-per-request is the escape hatch if needed.
- **[Out-of-band edits still drift]** → by design this change; `admin.reconcile` (content-hash) detects them and a full `admin.reindex` heals. The watcher is the deferred follow-up.
- **[Offline bake brittleness]** → fail-loud guards + a build-smoke that loads the model and the extensions catch a missing asset at build, not in production.

## Migration Plan

1. `services/search/index.py`: `update_file`, `remove_file`, `_refresh_fts`; keep `build` as the full path.
2. `app.py`: pass `search` to `EntityRouter`.
3. `routers/entity.py` (+ helpers): inject `SearchStore`; add the incremental call per write verb (table in D4).
4. `Dockerfile`, `.dockerignore`, `scripts/prefetch_assets.py`, deploy notes.
5. Tests: `update_file`/`remove_file` incl. FTS freshness after an edit; reindex-on-write through `entity.create/update/delete/move`; offline-load smoke.
6. Verify: full suite, a2lint, ty, strict-validate; a local `docker build` smoke (documented, run where Docker is available).

**Rollback:** revert the branch; search index is derived (rebuilt by `admin.reindex`); no vault mutation. The Dockerfile is additive.

## Open Questions

- Exact base image + CPU-torch index URL pin — resolved when the Dockerfile lands; keep it a single ARG so it is swappable.
- Whether `serve` should grow a `--vault` flag vs relying on WORKDIR — WORKDIR is fine for v0.1 (one vault per container); a `--vault` flag is a small a2kay/a2kit follow-up if multi-vault-per-image is ever wanted.
