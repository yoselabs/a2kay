## Context

See proposal.md for the measurements. State at commit 87f37d9:

- `services/watcher.py` runs `admin_router.reconcile()` on every debounced burst of entity
  paths. `reconcile` calls `reconciler.scan`, which walks and hashes every indexable file,
  synchronously, inside an `async def`. The docstring calls the cost for a2kay's own writes
  "worst case: a redundant scan"; on the live vault that scan is 20–71 s and freezes the loop.
- `IndexSet.apply(changed=, removed=)` already re-derives exactly the paths it is given.
  Only the scan in front of it is O(vault).
- `WriteScope` (`core/write_scope.py`) collects every path a write touches and hands them to
  history on outermost exit. `admin.reconcile` is a `verb.write`, which does not take the
  write guard; it never has.
- `HistorySync.sync` enters the write scope, then calls `_fetch_and_merge` in a thread:
  `git fetch` (timeout 120 s), `git lfs fetch` (timeout 600 s), merge, `lfs checkout`, all
  under the scope. After a merge that changed something it calls `admin_router.reconcile`
  (full scan again).
- `SearchIndex` marks the FTS index dirty on a write (`search_meta.fts_dirty`, persisted);
  `lex` calls `_ensure_fts`, which rebuilds the whole index inline (~10 s at 7.4k files).
  `Retrieval.search` builds the whole search index inline when it is empty.
- `anyembed.LocalEmbedder._ensure_model` loads lazily on first encode and has no lock.
- `build_components` (`app.py`) runs `index_vault(changed_only=True)` before it returns, and
  on `is_index_drift` sets `graph.db` aside and swaps in a fresh `GraphStore` before the
  frozen `Components` exists. `serve` builds components, then starts uvicorn. Uvicorn runs
  the ASGI lifespan startup **before** it binds its socket, so anything slow in the lifespan
  delays the bind as much as anything slow in `build_components`.
- `OwnerDaemon.poll_once` maps a live child with a failed probe to `down`; `supervise` then
  calls `start()`, which spawns a second child and rotates `daemon.log`.
- DuckDB is one connection per store, used only from the event loop thread (ADR-0029).
  A `cursor()` of that connection is a separate connection to the same database, safe to use
  from another thread.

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

### D1 — Scoped reconcile is the fix; skipping own writes is an optimisation on top

`reconciler.scan` and `reconciler.reconcile` gain `paths: Sequence[str] | None`. With
`paths`, the scan looks only at those vault-relative paths:

| on disk | placed by a kind | graph node | result |
|---|---|---|---|
| yes | yes | none | `created` |
| yes | yes | hash differs | `modified` |
| yes | yes | hash equal | nothing |
| yes | no | — | `orphan` |
| no | — | yes | `deleted` |
| no | — | none | nothing |

A path that names a directory (FSEvents may report a removed folder, not its files) expands
to the indexable files under it plus the indexed nodes whose path is under it. `paths=None`
keeps today's full scan, used by boot catch-up and the `admin.reconcile` verb.

`AdminRouter` gains `reconcile_paths(paths)`: not a verb, on no surface, audited as
`admin.reconcile_paths` with the path count, publishing the same `ChangeEvent`s as
`reconcile`. The watcher and history sync call it.

Scoped scan alone removes the O(vault) cost: an own write's path hashes equal to its node, so
it costs one file read and produces nothing. The own-write record removes even that, and
removes the reconcile call (and its audit row) for a burst that is all own writes:

- On outermost exit, `WriteScope` records each touched path with the sha256 of its bytes, or
  `None` when the path no longer exists, into an `OwnWrites` set it owns. Recording does not
  depend on history being configured.
- The watcher drops a burst path whose current bytes hash (or absence) matches its record,
  and consumes the record. Entries expire after 30 s, so a stale record cannot hide a later
  hand edit: a hand edit changes the bytes, so its hash never matches anyway.
- A burst can arrive before the write's scope exits (a slow write, e.g. a cold embed). If the
  watcher filtered then, the path would not be recorded yet, and a scoped reconcile racing a
  write that has put the file on disk but not indexed it would publish a second event. So the
  watcher enters the write scope (label "external edit", principal `fs`) **before** it
  filters: the write finishes and records first. Filter, scoped reconcile, hand-edit stamps
  and the batch commit all run in that one scope. Scoped, it holds the guard for a few
  milliseconds per path, not 20–71 s.

Alternative rejected: suppressing watcher events while a scope is open. A hand edit made
during a write would be lost.

### D2 — The batch commit still runs on every burst

`vault-history` says a server write still dirty when the watcher's batch runs is committed by
the batch: the safety net behind "a commit failure never fails the write". So a burst that is
all own writes skips the reconcile but still runs `commit_external_edits` (one `git status`
under the scope, normally finding nothing). The requirement's sentence "the watcher SHALL NOT
need to tell a2kay's own writes from outside edits" becomes false and is restated.

Ontology edits (`.a2kay/ontology/*.yml`) keep the full `admin.reindex`: a changed kind
re-derives every entity of it.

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
  plus one rebuild. Hybrid search still finds a new entity at once through the vector leg,
  which is written inline per chunk.
- Outside `serve` (CLI, tests without the service), `SearchIndex` keeps an explicit
  `refresh_fts()` the caller can run; `admin.reindex` runs it inline as today.

Risk: DuckDB's FTS `overwrite` drops and recreates the `fts_main_search_chunks` schema while
`lex` reads it on another connection. MVCC should give the reader the old snapshot. Task 3.3
pins it with a test that runs `lex` in a loop during a rebuild. If DuckDB raises a catalog
conflict there, the fallback is to run the rebuild on the loop connection from the background
task: still a ~10 s stall, but once per write burst instead of once per search, and it is
removed for good by the store worker thread.

### D5 — Search never builds an index on the request path

`Retrieval.search` stops calling `IndexSet.rebuild()` on an empty search index. An empty index
is built by boot catch-up (D7), in batches: chunks embedded in a worker thread (no DuckDB),
rows inserted on the loop per batch, one FTS refresh at the end. A search while that runs
returns the hits indexed so far. This happens on a first-ever boot or after an embedding
model change, never on a normal boot (the index is persisted).

### D6 — The embedder is warmed at boot

`anyembed.LocalEmbedder` gains `warm()` and a lock around `_ensure_model`, so a warm-up and
a first encode racing in two threads load the model once (shelf evolve, new `anyembed` tag).
`a2kay.services.search.embed.warm()` wraps it and maps `AnyEmbedError` to
`SearchAssetMissingError` like the other two calls.

The serve lifespan starts `asyncio.to_thread(embed.warm)` as a task and does not await it.
A failure (model not baked) is logged once as a WARNING; serve keeps running, and the first
search or write raises `SearchAssetMissingError` exactly as today. A call that arrives during
the warm-up waits on the lock for the one load already in progress.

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
5. If the search index is empty, build it (D5).
6. Log one INFO line with counts and duration.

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
| watcher (surface-reconciler) | own create: no reconcile | `tests/services/test_watcher.py::test_own_write_burst_runs_no_reconcile` |
| | hand edit: that path only | `::test_hand_edit_reconciles_only_its_path` |
| | hand delete, folder delete | `::test_hand_delete_publishes_deleted`, `::test_folder_delete_prunes_nodes_under_it` |
| | hand edit after own write | `::test_hand_edit_after_own_write_is_reconciled` |
| | burst before scope exit | `::test_burst_before_scope_exit_waits_then_drops` |
| | quiet vault | existing |
| batch (vault-history) | own-write burst still batches | `tests/services/test_history_watcher.py::test_own_write_burst_commits_leftover_dirty_write` |
| sync (vault-history) | write during slow fetch | `tests/services/test_history_sync.py::test_write_during_slow_fetch_does_not_wait` |
| | fetch failure takes no scope | `::test_fetch_failure_never_enters_scope` |
| | merged paths only | `::test_sync_reconciles_only_merged_paths` |
| FTS (vault-search) | no inline rebuild | `tests/services/search/test_fts_refresher.py::test_lex_never_rebuilds_inline` |
| | burst → one rebuild; write during rebuild → another | `::test_burst_coalesces`, `::test_write_during_rebuild_reschedules` |
| | lex during rebuild never errors | `::test_lex_concurrent_with_rebuild` |
| | dirty at boot | `::test_dirty_flag_at_start_schedules_rebuild` |
| empty index (vault-search) | search does not build | `tests/services/test_retrieval.py::test_search_on_empty_index_does_not_build` |
| embedder (vault-search) | warm once, racing call | `tests/services/search/test_embed_warm.py` |
| bind first (serve-single-owner) | port within 3 s, read, write, delete race, drift | `tests/test_serve_boot.py` |
| supervisor (owner-daemon-supervisor) | unresponsive, no spawn, no rotate | `tests/owner/test_daemon_supervise.py` |

## Risks / Trade-offs

- [FTS overwrite under concurrent reads] → D4 risk paragraph; test 3.3 decides, fallback named.
- [Warm-up in a thread holds the GIL during heavy imports] → the loop slows, it does not stop;
  measured acceptable if the 3 s bind test still passes with warm-up running.
- [Writes still embed on the loop] → 0.19 s warm for 20 chunks; the store worker thread
  removes it later.
- [Reads during a first-ever boot see a partial graph] → rare (fresh install); preferred over
  `ECONNREFUSED` or a session-long failed server.
- [A write waits for a catch-up batch or a sync merge with no deadline] → bounded by batch
  size and local merge time; `busy` lands with the store worker change.
