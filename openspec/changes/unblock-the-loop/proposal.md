## Why

The server is one asyncio process, and slow steps around a write still run on its event loop
or under its write guard. Measured on the owner's machine (research note `07-reliability`,
7.4k-file vault) and on a 6,000-entity fixture:

- The first lexical search after a write rebuilds the whole DuckDB FTS index inline: ~10 s.
- History sync holds the process-wide write guard across `git fetch` (timeout 120 s) and
  `git lfs fetch` (timeout 600 s), at boot and about every 10 minutes. Every writer waits. After
  a merge it reconciles the whole vault.
- `serve` runs boot indexing (~60–100 s live, 52–71 s on the fixture, warm or cold) before it
  binds :8000. A client that connects during a restart gets `ECONNREFUSED` (20 refusals in one
  session of the review).
- The supervisor respawns a daemon whose probe fails even when the process is alive. The
  second child can only lose the DuckDB lock, and the respawn rotates `daemon.log` under the
  running child. Latent today; a loop stall longer than the probe timeout triggers it.

Already shipped from this draft's first version, and removed from it: the watcher's full-vault
reconcile after every own write (`watcher-own-writes`), and the search build and model load on
the request path (`search-cold-start`, with its own design).

None of this needs a new wire shape.

## What Changes

- History sync runs `git fetch` and `git lfs fetch` outside the write scope. The scope covers
  only the local steps: commit the hand edits, merge, fill LFS pointers. After a merge it
  re-indexes only the paths the merge changed (`reconcile_paths`).
- A write no longer leaves the keyword index to the next search. A debounced background task
  rebuilds it off the event loop; `lex` serves the previous index until then.
- `serve` binds its port before boot indexing. Boot catch-up runs as a background task in
  short batches under the write guard. Reads during catch-up answer from the persisted graph;
  writes wait for the current batch only.
- The supervisor gains an `unresponsive` state: a live child whose probe fails is never
  respawned. Respawn happens only after the process exits.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `vault-history`: sync does network I/O outside the write scope and re-indexes merged paths
  only.
- `vault-search`: keyword index rebuilt in the background; "immediately searchable" restated per
  leg.
- `serve-single-owner`: the server accepts connections before boot indexing finishes.
- `owner-daemon-supervisor`: `unresponsive` state; respawn only on process exit.

## Impact

- Code: `services/history_sync.py`, `services/search/index.py`, `app.py` (boot index moves out
  of `build_components`), `serve.py` (lifespan tasks), `services/graph_store.py` (in-place
  reset on index drift), `owner/daemon.py`, the menu bar's state mapping.
- Shelf: `git-porcelain` may need a "paths changed between two revisions" call.
- No MCP wire change, no error-code change, no data migration.
- Out of scope, next change: the store worker thread, the guard deadline and the `busy` code,
  create dedupe, query-bound cursors.
- Open question before the keyword refresher lands: own-write freshness (design.md).
