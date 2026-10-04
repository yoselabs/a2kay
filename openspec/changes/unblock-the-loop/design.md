## Context

See proposal.md for the measurements. This draft was written at 87f37d9; two changes have
since shipped parts of it, and it now holds only the rest:

- `watcher-own-writes` (archived): the fs-watcher drops a2kay's own writes and reconciles only
  a burst's paths (`reconciler.scan(paths=)`, `AdminRouter.reconcile_paths`). The draft's old
  D1/D2 are that change's design.
- `search-cold-start` (archived): the search build is lexical and runs off the loop on its own
  cursor; a `search-warm` serve service builds the index and fills embeddings in the
  background; writes never embed; `core/off_loop.to_thread_joined` waits for its thread on
  cancel. This supersedes the draft's old D5 (search never builds on the request path) and D6
  (warm the embedder at boot) with a different design: a cold search still builds, keyword-only
  and off the loop.

State today:

- `HistorySync.sync` enters the write scope, then calls `_fetch_and_merge` in a thread:
  `git fetch` (timeout 120 s), `git lfs fetch` (timeout 600 s), merge, `lfs checkout`, all
  under the scope. After a merge that changed something it calls `admin_router.reconcile`
  (full scan). `reconcile_paths` now exists for it to call instead.
- `SearchIndex` marks the FTS index dirty on a write (`search_meta.fts_dirty`, persisted);
  `lex` calls `_ensure_fts`, which rebuilds the whole BM25 index inline on the loop (~10 s at
  7.4k files; 56 ms on the 890-entity bench fixture).
- `build_components` (`app.py`) runs `index_vault(changed_only=True)` before it returns, and
  on `is_index_drift` sets `graph.db` aside and swaps in a fresh `GraphStore` before the
  frozen `Components` exists. `serve` builds components, then starts uvicorn. Uvicorn runs
  the ASGI lifespan startup **before** it binds its socket, so anything slow in the lifespan
  delays the bind as much as anything slow in `build_components`. The watcher spike measured
  52–71 s from spawn to bound port on a 6,000-entity fixture, cold or warm: a warm boot still
  re-reads and YAML-parses every file in `iter_stored` (17.8 s of 19.7 s in a profile).
- `OwnerDaemon.poll_once` maps a live child with a failed probe to `down`; `supervise` then
  calls `start()`, which spawns a second child and rotates `daemon.log`.
- DuckDB is one connection per store, used only from the event loop thread (ADR-0029).
  A `cursor()` of that connection is a separate connection to the same database, safe to use
  from another thread; search-cold-start's build already relies on it.

## Goals / Non-Goals

**Goals:**

- No step on a write's path or a search's path scans the vault or rebuilds an index.
- No network I/O while the write guard is held.
- The port accepts connections within seconds of process start, whatever the vault size.
- A supervisor never spawns a second child over a live one.
- Every behaviour here is pinned by a scenario that maps to one test.

**Non-Goals:**

- A store worker thread that moves all DuckDB work off the loop (07 §4.1.2). Writes still
  index and embed on the loop; what goes is the O(vault) work around them.
- A deadline on the write guard and the `busy` error code (07 §4.1.3). A write during a sync
  merge or a catch-up batch still waits, as today, but now for seconds at most.
- Create dedupe, `request_id`, query-bound cursors (07 §4.3, §4.5): they ride `mcp-wire-v2`.
- The client-disconnect log filter and the "verb > 5 s" WARNING (07 §4.2 kos, §4.1.7).
- An incremental lexical index. The FTS index is still rebuilt whole, only elsewhere.
- A readiness gate before advertising tools. Rejected in 07 §5: Claude Code fails the server
  for the session after its 30 s connect timeout.

## Decisions

### D3 — History sync: network outside the scope, merged paths only

`sync` becomes:

1. Remote lock taken (pushes and syncs still never overlap).
2. `git fetch`, then `git lfs fetch` for the remote branch — **no write scope**. A
   `RemoteError` here returns the classified failure; no scope was ever entered.
3. Write scope `sync`: commit the hand edits left dirty, merge, `lfs checkout`. All local,
   sub-second in the common case.
4. Scope released, then `reconcile_paths(<paths the merge changed>)`.
5. Push, remote lock released.

Lock order is remote lock → scope. Push takes only the remote lock; verbs take only the scope;
no cycle. A verb that commits between fetch and merge is fine: the merge joins the fetched
branch into whatever `HEAD` is then.

The changed paths are `git diff --name-only <HEAD before>..<HEAD after>`. If `git-porcelain`
has no such call, it is grown there (evolve, AGENTS.md §3), not hand-rolled in a2kay.

### D4 — The keyword index is rebuilt by a background refresher

- A write still sets `fts_dirty` (persisted) and now also bumps an in-process generation
  counter and pokes an `FtsRefresher` serve service.
- The refresher debounces 2 s, then runs one rebuild at a time (single-flight). The rebuild
  runs `PRAGMA create_fts_index(..., overwrite=1)` in a worker thread on its **own DuckDB
  cursor** of the search store, so the loop keeps serving while it runs.
- On completion it clears `fts_dirty` only if the generation did not move during the rebuild;
  otherwise it schedules another rebuild. A burst of writes costs one or two rebuilds.
- At serve start, a set `fts_dirty` (a crash between write and rebuild) schedules a rebuild.
- `lex` never rebuilds. It reads whatever FTS index exists, which may lag by the debounce
  plus one rebuild. Since search-cold-start a write no longer embeds inline, so the vector leg
  does not cover that lag either: an agent's own create is unfindable until the refresher
  settles (about 2 s plus one rebuild). See Open questions.
- The rebuild thread goes through `core/off_loop.to_thread_joined`, so teardown waits for it.
- Outside `serve` (CLI, tests without the service), `SearchIndex` keeps an explicit
  `refresh_fts()` the caller can run; `admin.reindex` runs it inline as today.

Risk: DuckDB's FTS `overwrite` drops and recreates the `fts_main_search_chunks` schema while
`lex` reads it on another connection. MVCC should give the reader the old snapshot. Task 3.3
pins it with a test that runs `lex` in a loop during a rebuild. If DuckDB raises a catalog
conflict there, the fallback is to run the rebuild on the loop connection from the background
task: still a ~10 s stall, but once per write burst instead of once per search, and it is
removed for good by the store worker thread.

### D7 — Bind first; boot catch-up is a background task

`build_components` gains `boot_index: Literal["inline", "deferred"] = "inline"`. One-shot CLI
commands keep `inline` (they have no loop to free). `serve`, both transports, passes
`deferred` and the lifespan starts a `boot_catch_up` task. Because uvicorn binds only after
lifespan startup returns, the lifespan does only fast work inline: spoke bind, `lfs_ready`,
`recover_at_boot` (a `git status` and at most one commit), task creation.

`boot_catch_up`:

1. Read every node's `(path, content_hash)` from the graph, on the loop (one query).
2. Walk and hash the vault in a worker thread (file I/O only, no DuckDB).
3. Diff to `changed` and `removed`.
4. Apply in batches (at most 64 paths), each under the write guard, yielding to the loop
   between batches. A path in `removed` is re-checked against disk at apply time, so a create
   that landed meanwhile is not pruned. A path in `changed` is re-read at apply time, so a
   write that landed meanwhile is indexed as it now is.
5. Log one INFO line with counts and duration.

Boot catch-up publishes no `ChangeEvent`s, as boot indexing does not today.

**Reads during catch-up** answer from the persisted graph at once: no wait, no error, no
marker on the wire. The graph already matches the vault except for files edited out of band
while the server was down, and those converge as batches land. On a first-ever boot the graph
starts empty and fills batch by batch; reads see what is indexed so far.

**Writes during catch-up** wait on the write guard for at most the current batch, then run.
No readiness state machine, no new error. The guard deadline and `busy` are the next change.

**Index drift** (`duckdb/duckdb#26106`) can now surface after `Components` is frozen.
`GraphStore` gains `reset()`: under the guard, close the connection, set the file aside, open
a fresh database in place. The object every component holds stays the same object. Catch-up
then continues as a full index. Alternative rejected: exiting so the supervisor restarts —
it kills stdio sessions, and nothing supervises a stdio server.

### D8 — `unresponsive`: a live child is never respawned

`DaemonState` gains `unresponsive`.

- `poll_once`: child exited → `down` or `conflict`, as today. Child alive and probe `up` →
  `up`. Child alive and probe failed: `starting` stays `starting` (startup has its own
  timeout); any other state becomes `unresponsive`, with the probe's reason.
- `supervise`: `unresponsive` never respawns. It returns to `up` when a probe answers, or
  goes `down` when the process exits, and then the existing backoff and budget apply.
- `start()` refuses to spawn while `self._proc` is alive and returns the current state.
  Defence in depth: no future caller can double-spawn.
- `_rotate_log` runs only on a real spawn, so a live child's log is never rotated under it.
- The menu bar maps `unresponsive` to its own label ("not answering"), not `down`, and keeps
  Restart available as the human's way out.

## Test mapping

| Requirement (capability) | Scenario | Test |
|---|---|---|
| sync (vault-history) | write during slow fetch | `tests/services/test_history_sync.py::test_write_during_slow_fetch_does_not_wait` |
| | fetch failure takes no scope | `::test_fetch_failure_never_enters_scope` |
| | merged paths only | `::test_sync_reconciles_only_merged_paths` |
| FTS (vault-search) | no inline rebuild | `tests/services/search/test_fts_refresher.py::test_lex_never_rebuilds_inline` |
| | burst → one rebuild; write during rebuild → another | `::test_burst_coalesces`, `::test_write_during_rebuild_reschedules` |
| | lex during rebuild never errors | `::test_lex_concurrent_with_rebuild` |
| | dirty at boot | `::test_dirty_flag_at_start_schedules_rebuild` |
| bind first (serve-single-owner) | port within 3 s, read, write, delete race, drift | `tests/test_serve_boot.py` |
| supervisor (owner-daemon-supervisor) | unresponsive, no spawn, no rotate | `tests/owner/test_daemon_supervise.py` |

## Risks / Trade-offs

- [FTS overwrite under concurrent reads] → D4 risk paragraph; test 3.3 decides, fallback named.
- [The search-warm model import holds the GIL for much of its 12–40 s] → it waits 30 s after
  start (search-cold-start D6); the 3 s bind test must still pass with it running.
- [Reads during a first-ever boot see a partial graph] → rare (fresh install); preferred over
  `ECONNREFUSED` or a session-long failed server.
- [A write waits for a catch-up batch or a sync merge with no deadline] → bounded by batch
  size and local merge time; `busy` lands with the store worker change.

## Open questions

- **Own-write freshness under the refresher.** Today `lex` rebuilds inline, so an agent finds
  its own create on the next search. With D4 and no inline embedding (search-cold-start), it
  does not until the refresher settles. Options: rebuild the keyword index for a write's own
  file synchronously when it is small; have `search` wait for a pending refresh up to a short
  deadline; or accept the ~2 s lag. Decide before task 3.
