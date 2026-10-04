# Spike: the watcher's full reconcile after own writes (2026-10-04)

Question: is the fs-watcher's full-vault reconcile, run after each a2kay write, what stalls
the server? Does "skip own writes + reconcile only the changed paths" fix it?

**Verdict: yes to both.** On a 6,000-entity fixture vault, every create triggered one
full reconcile that blocked the event loop for 6–87 s; the create's latency equalled
that reconcile. With the fix: zero reconciles for own writes, create 0.3–0.8 s median,
max loop block 0.09–0.12 s.

Branch `spike/watcher-own-writes` (spike commits on top of 629cdfa), worktree
`/Users/example-user/Workspaces/a2kay/.claude/worktrees/agent-a345fe833c76df4a9`. Not pushed.

## Results

Each pair (before, after) ran back to back, so both runs saw the same machine load. Each run:
10 `entity_create` (source kind) calls over MCP Streamable HTTP, 2.5 s apart, with a
separate-thread client reading an entity every 200 ms.

| run | load avg (1 min) | create median | create max | reconciles (each) | loop blocked / window | max loop block | read max |
|---|---|---|---|---|---|---|---|
| before, pair 1 | 13.5 | 18.2 s | 87.7 s | 10 full (5.9–86.7 s) | 294 s / 341 s | 86.7 s | 86.7 s |
| after, pair 1 | 21.6 | 0.83 s | 4.6 s | 0 | 0.4 s / 51 s | 0.12 s | 0.21 s |
| before, pair 2 | 7.3 | 7.7 s | 7.9 s | 10 full (6.4–7.7 s) | 73 s / 108 s | 7.7 s | 7.8 s |
| after, pair 2 | 7.8 | 0.34 s | 0.58 s | 0 | 0.17 s / 37 s | 0.09 s | 0.10 s |

- In the quiet pair (pair 2), all 10 "before" creates took their reconcile's duration plus
  ~0.15 s. Under load (pair 1) the gap grew to 3–9 s on some creates, because embedding
  and the commit slowed down as well. The burst fires 1.6 s after the file write, while the
  create is still embedding or committing, and the synchronous scan holds the loop until it
  ends. This matches the 15:50:21 trace in `07-reliability.md`.
- Every "after" run still saw 10 watcher bursts (the batch commit ran each time), but the
  own-writes filter emptied all 10, so no reconcile ran.
- "After" pair 1 creates of 3–4.6 s did not come from the loop: the max block was 0.12 s
  in that run. The likely cause is the git commit (`to_thread`) slowed by load average 21.
  This was not split out.
- Scoped reconcile of one hand-edited path: **5.8 ms**. A full scan on the same vault took
  8.9 s in the same process.
- Full-scan cost moves with machine load: 6.1–7.8 s quiet, 18.5 s and 78 s under load.
  The owner's 20–71 s on 7.4k files fits that range (Defender was busy on this machine too).

### Boot to port bound (unchanged by this spike)

`a2kay serve --transport http` on the 6k vault, timed from spawn to TCP accept:

| boot | port bound after |
|---|---|
| cold (no derived DBs) | 52.4 s |
| warm | 52.7 s |
| warm, under load | 71.4 s |

A warm boot costs almost as much as a cold one. In a profile of a warm `build_components`
(21 s in that process), 17.8 s of 19.7 s is `iter_stored`: it re-reads and YAML-parses
every file (ruamel 9 s, `open` 3.9 s) to decide what is "changed". So
`index_vault(changed_only=True)` is still O(vault) parse work, and it all runs before bind.
Bind-first (design D7) is still needed. A cheap pre-filter (mtime+size, or a raw-bytes hash
before parsing) would also cut catch-up itself.

## What changed (spike code)

- `core/own_writes.py` (new): `OwnWrites`, a map from vault-relative path to sha256 of its
  bytes (or `None` when the file was removed). Entries expire after 30 s and are used up
  when matched.
- `core/write_scope.py`: `WriteScope(vault=)`. When the outermost scope exits, still
  holding the guard and before the history commit, it records every touched path.
  `app.py` passes `layout.vault_root`.
- `services/reconciler.py`: `scan`/`reconcile` take `paths=`. With paths, nodes come from
  `nodes_at_paths` (no `all_nodes`) and only those files are hashed. A path naming an
  existing folder expands to the `.md` files under it. A missing path with no exact node
  expands to the nodes under it (the folder-delete case). Post-apply event lookup uses
  `nodes_at_paths` even on a full reconcile. File-backed nodes win over derived nodes on
  the same path.
- `services/graph_store.py`: `nodes_under(rel_dir)`.
- `routers/admin.py`: `reconcile_paths(paths)`. It is not a verb and is on no surface. It
  publishes the same events as `reconcile`.
- `services/watcher.py`: for an entity burst it maps paths to vault-relative ones, then
  enters `write_scope(label="external edit", principal="fs")`. Inside the scope it drops
  own-write matches, and if any paths remain it runs `reconcile_paths` and stamps hand
  edits. The batch commit still runs on every burst (design D2). Ontology edits still run
  a full `reindex`.
- Tests: `test_scoped_scan_looks_only_at_the_given_paths`,
  `test_scoped_reconcile_prunes_a_removed_folder` (reconciler);
  `test_own_create_runs_no_reconcile`, `test_hand_edit_reconciles_only_its_path`
  (watcher e2e). `make test-fast`: 1982 passed. ruff, format, pyrefly and lint-imports
  are clean. The full `make check` gate was not run.

Reconcile was not moved off the loop. Once the reconcile is scoped it costs about one file
read per path, and moving it to a thread would put DuckDB on a second thread (ADR-0029).

## Method

- Fixture: `gen.py` writes 6,000 fictional entities to a `k`-pack vault: 400 companies,
  1,500 people, 300 projects with 5 decisions each, 150 researches, 1,800 sources and 350
  captures. Bodies are random words from a fixed list (seeded), and projects link to a
  company. The vault is a git repo with one seed commit (history on). No real data. The
  first generation had 5 duplicate decision ids. They were fixed before any reported run.
  The scripts are in the session scratchpad:
  `/private/tmp/claude-501/-Users-example-user-Workspaces-a2kay/168c876b-bb0d-4b96-bc4d-468d2a6512e3/scratchpad/scale/`
  (`gen.py`, `bench.py`, `boot.py`, `prof_boot.py`, `run_pairs.sh`, `result-*.json`).
  The scratchpad is temporary. Copy the scripts into the repo if the latency-budget test
  (07 §4.1.7) is to reuse them.
- Bench: `bench.py`. It runs `build_components` and then
  `build_serve_server(transport="http", enable_spoke=False)`, served by `serve_mcp` on a
  loopback port, so the lifespan and every on-serve service runs, including the real
  watcher with its 1.6 s debounce. One warm-up create runs outside the measured window.
  The server, the writer client and a loop-lag monitor (20 ms ticks; "blocked" means the
  sum of lags over 50 ms) share one loop. The reader runs in its own thread with its own
  loop, so its requests arrive on schedule while the server's loop is blocked.
- "Before" is the same build with the watcher's burst handler patched back to the old body
  (`await admin_router.reconcile()` + stamp), selected with `BENCH_MODE=full`. Pairs ran
  back to back. Loop-wide side effects of the fix (recording own writes) stay on in both
  modes; recording costs one file read per write.
- Boot: `boot.py` spawns the worktree's `a2kay serve` with a fresh `A2KAY_CONFIG_HOME` and
  polls the port.

## Caveats

- The machine was shared and noisy: load average 7–22, other agents' test runs, Defender
  scanning. Absolute "before" numbers vary 10x with load (per-reconcile 5.9 s to 87 s). The
  before/after ratio holds in both pairs. An earlier, unpaired baseline run (load ~17,
  reconciles 5.9–100 s) is left out of the table for that reason.
- The search index was never built on the fixture (no search ran). Creates embed their own
  chunks. The ~10 s FTS rebuild on the first lexical search after a write (07 §2) is not
  measured here and is not fixed.
- Only the watcher path was measured. `HistorySync` still calls the full `reconcile` after
  a merge, and still holds the guard across fetch (design D3). The write guard has no
  deadline. Writes still index and embed on the loop.
- Own-write filtering depends on the write scope reporting every path it writes. A path
  written outside a scope, or not reported, falls through to the scoped reconcile. That is
  still correct, just not free.
- The full reconcile's post-apply lookup also changed shape. It is now
  `nodes_at_paths(created+modified)`, an `IN` list as long as the divergence (up to the
  whole vault on a first `admin.reconcile` over an empty graph). This was not measured at
  that size.
- No `admin.reconcile_paths` audit row. The design wants one (path count).
- The race "burst arrives before the scope exits" is handled by entering the scope before
  filtering, but no test covers it.
