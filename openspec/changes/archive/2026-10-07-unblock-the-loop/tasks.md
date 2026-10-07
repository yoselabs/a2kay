The first draft's sections 1 and 4 shipped as `watcher-own-writes` and `search-cold-start`;
its keyword refresher (old 3) was dropped (search is SQLite FTS5 now) and bind-first (old 5)
moved to a follow-up, measured again after section 1.

## 1. File stamps decide what a scan parses (graph-index)

- [x] 1.1 Tests first in `tests/services/test_reconcile_skips_unchanged_files.py`, one per scenario, counting `read_document` calls. Verify: they fail before 1.2–1.4
- [x] 1.2 `services/files/walk.py`: `FileStamp`, `stamp_of`; `iter_stored` stats before it reads and carries `stamp` on `StoredEntity`
- [x] 1.3 `graph_store_schema.py`: `file_stamp` created on every open, outside `SCHEMA_VERSION`; `graph_store.py`: `file_stamps`, `set_file_stamps`, `delete_file_stamps`, `keep_file_stamps`
- [x] 1.4 `graph_indexer.index_vault` records the stamps of every file it met; `GraphIndex.apply` drops removed paths' stamps; `reconciler.scan` skips a file whose stamp matches and reports `restamped`, which `reconcile` records. Verify: 1.1 passes
- [x] 1.5 Measure on a copy of the owner's derived stores against the live vault (read-only): `build_components` twice. Recorded in design.md D1

## 2. History sync: network outside the scope (vault-history)

- [x] 2.1 Tests first in `tests/services/test_history_sync.py` with a fake remote that can hold `fetch` and `lfs fetch` open: a write during a slow fetch does not wait for it; a slow LFS download does not hold the write scope; a failed fetch never takes the write scope (a scope spy records zero entries, no commit); after a merge that changes one of 200 entities, the re-index parses only that file (parse spy). Existing sync scenarios stay green. Verify: they fail before 2.2
- [x] 2.2 `services/history_sync.py`: split `_fetch_and_merge` into `_fetch` (fetch + LFS fetch, remote lock, no scope) and `_merge_locally` (scope: record dirty, merge, LFS checkout); the catch-up reconcile runs after the scope is released. Verify: 2.1 passes

## 3. Supervisor: `unresponsive` (owner-daemon-supervisor)

- [x] 3.1 Tests first in `tests/test_owner_daemon.py` with a fake process and fake probe: a live child that stops answering is `unresponsive`, with no second spawn and no rotation across repeated `supervise()`; an unresponsive child that answers again is `up` with the budget reset; an unresponsive child that exits is `down` and respawned under backoff; `start()` never spawns over a live child. Existing crash, crash-loop and conflict scenarios stay green. Verify: they fail before 3.2
- [x] 3.2 `owner/daemon.py`: `DaemonState.unresponsive`; `poll_once` maps alive + failed probe to `unresponsive` (except during `starting`); `supervise` never respawns it; `start()` returns early while `self._proc` is alive. Verify: 3.1 passes
- [x] 3.3 Menu bar: map `unresponsive` to its own label ("not answering") and icon, Restart enabled; extend the menu-bar state tests

## 4. Close

- [x] 4.1 Restart the owner's daemon on the new code; record start-to-accept time for the first start (writes stamps) and a second one. Measured 2026-10-07 from `launchctl bootstrap` to the port answering: 81 s, then 4 s
- [x] 4.2 `docs/glossary.md`: "file stamp"
- [x] 4.3 `openspec validate unblock-the-loop --strict`
- [x] 4.4 `make check` green across the whole codebase
