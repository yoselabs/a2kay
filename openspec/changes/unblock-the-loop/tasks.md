## 1. Watcher: own writes skipped, burst paths only (surface-reconciler, vault-history)

- [ ] 1.1 Tests first in `tests/services/test_reconciler.py`: `scan(paths=...)` covers every row of the design's D1 table (created, modified, unchanged, orphan, deleted, absent-and-unindexed) and a directory path that expands to the files and nodes under it; a counting walk/read spy proves no file outside `paths` is read. Verify: they fail before 1.4
- [ ] 1.2 Tests first in `tests/core/test_write_scope.py`: outermost exit records each touched path with its bytes hash, or `None` for a removed path, with and without a history recorder; a nested scope records nothing until the outer exits; a record expires after 30 s (fake clock). Verify: they fail before 1.5
- [ ] 1.3 Tests first in `tests/services/test_watcher.py`, one per surface-reconciler scenario: an a2kay write costs no reconcile; a hand edit reconciles only its own path (200-entity fixture, read spy); a hand delete; a deleted folder; a hand edit after an a2kay write; a burst before the write finishes waits, then drops. In `tests/services/test_history_watcher.py`: a server write whose commit failed is committed by the next burst. Existing "auto-reconciled" and "quiet vault" tests stay green. Verify: they fail before 1.6
- [ ] 1.4 `services/reconciler.py`: `scan`/`reconcile` take `paths: Sequence[str] | None`; `None` keeps the full scan. Verify: 1.1 passes
- [ ] 1.5 `core/write_scope.py`: an `OwnWrites` record owned by `WriteScope`, filled on outermost exit before the commit, with `matches(path, current) -> bool` that consumes and a 30 s expiry. Verify: 1.2 passes
- [ ] 1.6 `routers/admin.py`: `reconcile_paths(paths)`, not a verb, on no surface, audited as `admin.reconcile_paths`, publishing the same events. `services/watcher.py`: enter the write scope ("external edit", `fs`) first, then drop own-write paths, `reconcile_paths` the rest (skip when empty), stamp hand edits, run the batch commit. Rewrite the module docstring's "worst case: a redundant scan". Verify: 1.3 passes

## 2. History sync: network outside the scope, merged paths only (vault-history)

- [ ] 2.1 Tests first in `tests/services/test_history_sync.py` with a fake remote that can hold `fetch` and `lfs fetch` open: a write during a slow fetch does not wait for it; a slow LFS download does not hold the write scope; a failed fetch never takes the write scope (a scope spy records zero entries, no commit); a sync re-indexes only what the merge changed (200-entity fixture, read spy). Existing sync scenarios stay green. Verify: they fail before 2.3
- [ ] 2.2 If `git-porcelain` has no "paths changed between two revisions" call, add it in the shelf clone with its own tests and tag, then pin the tag (AGENTS.md §3; never commit a `path=` source). Verify: `uv lock` resolves the tag, the shelf guard passes
- [ ] 2.3 `services/history_sync.py`: split `_fetch_and_merge` into `_fetch` (fetch + LFS fetch, remote lock, no scope) and `_merge_locally` (scope: record dirty, merge, LFS checkout); record `HEAD` before the merge; after the scope, `reconcile_paths(changed)` instead of the full `admin_router.reconcile`. `serve.py`: pass `reconcile_paths` as the sync's re-index. Verify: 2.1 passes

## 3. Keyword index rebuilt in the background (vault-search)

- [ ] 3.1 Tests first in `tests/services/search/test_fts_refresher.py`, one per scenario: a keyword search after a write does not rebuild (rebuild counter stays 0 on the request path); a burst of ten writes costs one rebuild and clears the mark; a write during a rebuild (rebuild held by a gate) leaves the mark set and causes another rebuild, after which `lex` finds `quillback`; a stale mark found at start schedules a rebuild. Verify: they fail before 3.4
- [ ] 3.2 Update the existing test for "Keyword leg stays fresh after an incremental edit" to settle the refresher (or call `refresh_fts()`) before the `lex` assertion; update "A created entity is immediately searchable" to assert a `hybrid` hit before any refresh
- [ ] 3.3 Concurrency test `test_lex_concurrent_with_rebuild`: `lex` in a loop on the store's connection while `create_fts_index(overwrite=1)` runs on a cursor in a thread, on a 2k-chunk fixture; no search raises. This decides D4's fallback: if it fails, record the DuckDB error in design.md and switch the refresher to the loop connection
- [ ] 3.4 `services/search/index.py`: remove `_ensure_fts` from `lex`; keep the durable `fts_dirty` mark; add a generation counter and `refresh_fts(conn)` that clears the mark only when the generation did not move. New `FtsRefresher` serve service (2 s debounce, single-flight, rebuild via `asyncio.to_thread` on a cursor); register it in `serve.py` in the Invariant-D order before the stores close. Verify: 3.1–3.3 pass
- [ ] 3.5 `admin.reindex` keeps rebuilding the keyword index inline; CLI paths outside `serve` call `refresh_fts()` where they relied on `lex` rebuilding. Verify: existing reindex and CLI search tests pass

## 4. Search never builds on the request path; embedder warmed (vault-search)

- [ ] 4.1 Tests first in `tests/services/test_retrieval.py`: a search on an empty index returns at once and calls no `rebuild`. In `tests/test_serve_boot.py`: the boot task builds an empty index and both notes are found by `hybrid` and `lex`. Verify: they fail before 4.4
- [ ] 4.2 Tests first in the shelf clone for `anyembed`: `warm()` loads once; `warm()` racing `embed_query` from two threads loads once (a counting fake loader); a failed load raises `AnyEmbedError`. Verify: they fail on the current tag
- [ ] 4.3 Tests first in `tests/services/search/test_embed_warm.py`: the first search after warm-up pays no model load; a search during a held warm-up shares the one load; a missing model logs one warning, the port still accepts, and `hybrid` search fails with `SearchAssetMissingError`. Verify: they fail before 4.5
- [ ] 4.4 `services/retrieval.py`: drop the inline `IndexSet.rebuild()`; boot catch-up (5.4) builds an empty index in batches, embedding in a worker thread. Verify: 4.1 passes
- [ ] 4.5 `anyembed`: lock around `_ensure_model`, public `warm()`; tag and pin. `services/search/embed.py`: `warm()` mapping `AnyEmbedError` to `SearchAssetMissingError`. `serve.py` lifespan: start `asyncio.to_thread(embed.warm)` as an unawaited task, log a failure once. Verify: 4.2 and 4.3 pass

## 5. Bind first, background boot catch-up (serve-single-owner)

- [ ] 5.1 Tests first in `tests/test_serve_boot.py` on throwaway vaults under `tmp_path`, one per scenario: the port accepts within 3 s on a 2,000-note fixture while a fake indexer holds catch-up open, and `initialize` succeeds; a read during catch-up is answered from the persisted graph; an edit made while down converges with no `ChangeEvent`; a write during catch-up waits only for one batch; a create during catch-up is not pruned; a corrupt graph (drift error injected) is replaced without a restart; a one-shot CLI command still indexes first. Verify: they fail before 5.5
- [ ] 5.2 Tests first in `tests/services/test_graph_store.py`: `GraphStore.reset()` sets the file aside, opens a fresh database in place, and keeps object identity; a component holding the store sees the fresh graph
- [ ] 5.3 `services/graph_store.py`: `reset()`. Verify: 5.2 passes
- [ ] 5.4 New `services/boot_catch_up.py`: read node hashes on the loop; walk and hash in a worker thread; diff; apply in batches of at most 64 paths under the write guard with a yield between; re-check each path on disk at apply time; on `is_index_drift` call `reset()` and continue as a full index; build an empty search index (4.4); one INFO line with counts and duration
- [ ] 5.5 `app.py`: `build_components(boot_index="inline" | "deferred")`; the drift recovery moves to 5.4 for `deferred`. `serve.py`: `serve` passes `deferred`; the lifespan keeps only spoke bind, `lfs_ready`, `recover_at_boot` and task creation inline, and starts `boot_catch_up` as a task cancelled with the other services. Update the `app.py` boot comment. Verify: 5.1 passes

## 6. Supervisor: `unresponsive` (owner-daemon-supervisor)

- [ ] 6.1 Tests first in `tests/owner/test_daemon_supervise.py` with a fake process and fake probe: a live child that stops answering is `unresponsive`, with no second spawn and no rotation across repeated `supervise()`; an unresponsive child that answers again is `up` with the budget reset; an unresponsive child that exits is `down` and respawned under backoff; `start()` never spawns over a live child. Existing crash, crash-loop and conflict scenarios stay green. Verify: they fail before 6.2
- [ ] 6.2 `owner/daemon.py`: `DaemonState.unresponsive`; `poll_once` maps alive + failed probe to `unresponsive` (except during `starting`); `supervise` never respawns it; `start()` returns early while `self._proc` is alive. Verify: 6.1 passes
- [ ] 6.3 Menu bar: map `unresponsive` to its own label ("not answering") and icon, Restart enabled; extend the menu-bar state tests

## 7. Close

- [ ] 7.1 Re-measure on a throwaway copy of a large fixture vault (never the real vault, AGENTS.md §2): `create` latency, a search right after a write, boot-to-accept time; record the numbers in this change's design.md
- [ ] 7.2 `docs/glossary.md`: "boot catch-up", "own write", "keyword refresher"
- [ ] 7.3 `openspec validate unblock-the-loop --strict`
- [ ] 7.4 `make check` green across the whole codebase
