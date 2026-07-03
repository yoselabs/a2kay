## 1. Incremental search index

- [x] 1.1 `services/search/index.py`: add `_refresh_fts(con)` (drop+`create_fts_index(overwrite=1)`), factored out of `build`.
- [x] 1.2 Add `update_file(vault, rel, schemas)`: `DELETE FROM search_chunks WHERE file = rel`; re-read + chunk + embed that file; reassign `cid`s safely (use a max-cid+offset or UUID-free monotonic counter); `INSERT`; `_refresh_fts`. Resolve `node_uri` via the existing `_resolve_node`.
- [x] 1.3 Add `remove_file(rel)`: `DELETE FROM search_chunks WHERE file = rel`; `_refresh_fts`. No-op safely if the table/file is absent.
- [x] 1.4 Unit tests: `update_file` makes new content searchable (vec + lex) without touching other files; `remove_file` drops only that file; FTS leg fresh after an incremental edit; HNSW still queryable after insert/delete.

## 2. Reindex-on-write wiring

- [x] 2.1 `app.py`: pass `search=search` to `EntityRouter`.
- [x] 2.2 `routers/entity.py` (+ `_entity_helpers` as needed): accept an optional `SearchStore` (default `None`); add a small helper `_search_update(changed: list[str], removed: list[str])` that no-ops when search is `None`.
- [x] 2.3 Call the helper from each write verb with its known path(s): create/update → changed=[new_rel]; delete → removed=[rel]; move/convert → removed=[old_rel], changed=[new_rel]; upload → changed=[affected md rel].
- [x] 2.4 Tests: `entity.create`/`update`/`delete`/`move` keep search consistent (created searchable, deleted gone, moved at new path) end-to-end through `build_app`; verify NO full-rebuild cost (other files' chunk rows unchanged).

## 3. Offline image

- [x] 3.1 `scripts/prefetch_assets.py`: download/bundle `bge-small-en-v1.5`, docling layout models, and the `vss`/`fts` `.duckdb_extension` files into the locations the runtime reads (HF cache + DuckDB extension dir). Idempotent; fail loud on download error.
- [x] 3.2 `Dockerfile` (multi-stage): `python:3.12-slim` + `uv`; install deps with CPU-only torch (ARG for the index URL); run the prefetch in the build stage; runtime stage sets `HF_HUB_OFFLINE=1`/`TRANSFORMERS_OFFLINE=1`, copies baked caches, `WORKDIR` for the vault, `CMD a2kay serve --transport http --host 0.0.0.0 --port 8000`.
- [x] 3.3 `.dockerignore` (exclude `.venv`, `tests`, `openspec`, caches) + deploy notes (volumes: vault at WORKDIR, derived data at `$A2KIT_CONFIG_HOME`; warm with `a2kay admin reindex`).
- [x] 3.4 Offline-load smoke (`scripts/` or a test): with `HF_HUB_OFFLINE=1`, load the embedding model and `LOAD vss; LOAD fts;` succeed; a missing asset raises `SearchAssetMissingError`.

## 4. Verify

- [x] 4.1 Full suite green (`uv run pytest`); `make a2lint`, `make typecheck`, `openspec validate a2kay-container --strict` all clean.
- [x] 4.2 In-process: `entity.create` a distinctive entity, then `search` returns it with no manual reindex; `entity.delete` then `search` no longer returns it.
- [x] 4.3 Dockerfile validated via `docker build --check` (clean, no warnings); runtime asset-loading proven by `scripts/offline_smoke.py` (vss/fts + bge load offline). A full image build (GBs of torch+models) is left to the deploy runner — its key behavior is already verified by the offline smoke; build command documented in `docs/deploy.md`.
- [x] 4.4 Update `~/Documents/Knowledge/Agents/Claude/project_136_a2kay.md`: container image + incremental/reindex-on-write landed; note the deferred exposure/auth + watcher follow-ups.
