## Context

See proposal.md for the measurements. The first draft (written at 87f37d9) also covered a
keyword-index refresher and bind-before-catch-up; two archived changes (`watcher-own-writes`,
`search-cold-start`) shipped other parts of it. This version holds what is left after
measuring where a start actually spends its time: parsing every file's frontmatter.

State today:

- `build_components` runs `_first_light`, which runs `reconcile` over every derived model
  before the port binds. `reconciler.scan` parses every indexable file (`read_document`) and
  compares `compute_version(doc)` with the node's `content_hash`. `content_hash` hashes the
  parsed canonical form, so only a parse can produce it.
- `HistorySync.sync` enters the write scope, then calls `_fetch_and_merge` in a thread:
  `git fetch`, `git lfs fetch`, merge, `lfs checkout`, all under the scope. Boot sync is a
  serve service with a 15 s fetch timeout; it does not delay the bind.
- `OwnerDaemon.poll_once` maps a live child with a failed probe to `down`; `supervise` then
  calls `start()`, which spawns a second child and rotates `daemon.log`.

## Goals / Non-Goals

**Goals:**

- A start with nothing changed answers within seconds, whatever the vault size.
- No network I/O while the write scope is held.
- A supervisor never spawns a second child over a live one.

**Non-Goals:**

- Binding the port before catch-up. Measured after D1 before deciding (follow-up bead).
- A raw-byte check that catches an edit keeping size and modified time (follow-up bead).
- The guard deadline and `busy` code, create dedupe, query-bound cursors.

## Decisions

### D1 — A file stamp decides which files a scan parses

- Table `file_stamp(path PRIMARY KEY, size, mtime_ns)` in `graph.sqlite`.
- Producer: `iter_stored` stats each file **before** reading it and carries the stamp on
  `StoredEntity`; `index_vault` records the stamps of every file it met, unchanged ones
  included, in one write after the walk. Every write path (verbs, watcher, sync, full index)
  goes through `index_vault`, so there is one producer.
- Order matters: stamp, then read. An edit landing between the two leaves a stamp older than
  the content's file, so the next scan parses the file again. The reverse order could record
  the new stamp beside the old content and hide the edit for good.
- Consumer: `scan` checks, per file: placed by a kind → has a node (else `created`) → stamp
  equal (skip) → parse and compare hashes. A parsed file with an unchanged hash goes into
  `ReconcileReport.restamped`, and `reconcile` records it; otherwise a file git rewrote with
  identical bytes would parse on every start.
- Cleanup: `GraphIndex.apply(removed=…)` drops those stamps; a whole-vault `index_vault`
  keeps only the stamps of files it met. A stale row cannot hide anything: a stamp is
  consulted only when a node exists at that path, and that node's indexing wrote it.
- No `SCHEMA_VERSION` bump. `migrate` runs `CREATE TABLE IF NOT EXISTS file_stamp` on every
  open, so an existing graph keeps its nodes; the first start after the upgrade parses every
  file once (no stamps), the next is fast. A bump would have emptied the graph and re-derived
  every entity.
- Trusting size + modified time: a file is treated as unchanged when both match. `cp -p` or
  `rsync -t` of different content with the same size defeats it; accepted by the owner
  (2026-10-07), with a raw-byte check as a separate follow-up.

Measured on a copy of the owner's derived stores against the live vault: start 1 (no stamps
yet) 20.3 s, start 2 1.7 s.

### D2 — History sync: network outside the scope

`sync` becomes:

1. Remote lock taken (pushes and syncs still never overlap).
2. `git fetch`, then `git lfs fetch` for the remote branch — **no write scope**. A
   `RemoteError` here returns the classified failure; no scope was ever entered.
3. Write scope `sync`: commit the hand edits left dirty, merge, `lfs checkout`. All local,
   sub-second in the common case.
4. Scope released, then the catch-up reconcile. With D1 it parses only the files the merge
   rewrote, so no list of merged paths is needed.
5. Push, remote lock released.

Lock order is remote lock → scope. Push takes only the remote lock; verbs take only the scope;
no cycle. A verb that commits between fetch and merge is fine: the merge joins the fetched
branch into whatever `HEAD` is then.

Dropped from the first draft: a `git-porcelain` call for "paths changed between two
revisions". `git merge` rewrites only the files that differ, and D1 skips the rest.

### D3 — `unresponsive`: a live child is never respawned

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
| catch-up stamps (graph-index) | all six | `tests/services/test_reconcile_skips_unchanged_files.py` |
| sync (vault-history) | write during slow fetch | `tests/services/test_history_sync.py::test_a_write_during_a_slow_fetch_does_not_wait_for_it`, `::test_a_slow_lfs_download_does_not_hold_the_write_scope` |
| | fetch failure takes no scope | `::test_a_failed_fetch_never_takes_the_write_scope` |
| | merged paths only | `::test_a_sync_reindex_parses_only_what_the_merge_changed` |
| supervisor (owner-daemon-supervisor) | unresponsive, no spawn, no rotate | `tests/test_owner_daemon.py` (unresponsive tests), `tests/test_menubar_state_view.py::test_unresponsive_has_its_own_glyph_and_line_and_stays_restartable` |

## Risks / Trade-offs

- [Same size, restored modified time] → not detected until the file changes again; D1.
- [First start after the upgrade is as slow as today] → once; the stamps are written by it.
- [A write waits for a sync merge with no deadline] → local merge only, sub-second in the
  common case; `busy` lands with the store worker change.
