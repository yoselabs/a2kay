## Why

The server is one asyncio process, and the slow steps around a write run on its event loop.
Measured on the owner's machine (research note `07-reliability`, 7.4k-file vault):

- After every a2kay write, the fs-watcher runs a full-vault `reconcile` on the loop: 20–71 s.
  Every write's latency equals that reconcile, and every session on the shared daemon stalls
  with it. The client's 60 s timeout fires, the client drops, and a write that already
  committed is reported as failed.
- The first lexical search after a write rebuilds the whole DuckDB FTS index inline: ~10 s.
- History sync holds the process-wide write guard across `git fetch` (timeout 120 s) and
  `git lfs fetch` (timeout 600 s), at boot and about every 10 minutes. Every writer waits.
- The embedding model loads lazily inside the first search or the first write: 4–21 s.
- `serve` runs boot indexing (~60–100 s) before it binds :8000. A client that connects during
  a restart gets `ECONNREFUSED` (20 refusals in one session of the review).
- The supervisor respawns a daemon whose probe fails even when the process is alive. The
  second child can only lose the DuckDB lock, and the respawn rotates `daemon.log` under the
  running child. Latent today; a loop stall longer than the probe timeout triggers it.

None of this needs a new wire shape. Fixing it removes nearly every failure the review saw
before the binding chain (`links-as-values` → `error-catalogue` → `mcp-wire-v2`) lands.

## What Changes

- The fs-watcher skips bursts made only of a2kay's own writes, and reconciles only the paths
  in a burst. A full-vault scan runs only for boot catch-up and a manual `admin.reconcile`.
  History sync re-indexes only the paths its merge changed.
- History sync runs `git fetch` and `git lfs fetch` outside the write scope. The scope covers
  only the local steps: commit the hand edits, merge, fill LFS pointers.
- A write no longer leaves the keyword index to the next search. A debounced background task
  rebuilds it off the event loop; `lex` serves the previous index until then. Search never
  builds an index on the request path.
- `serve` loads the embedding model in the background right after start.
- `serve` binds its port before boot indexing. Boot catch-up runs as a background task in
  short batches under the write guard. Reads during catch-up answer from the persisted graph;
  writes wait for the current batch only.
- The supervisor gains an `unresponsive` state: a live child whose probe fails is never
  respawned. Respawn happens only after the process exits.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `surface-reconciler`: the watcher skips own writes and reconciles burst paths only.
- `vault-history`: sync does network I/O outside the write scope and re-indexes merged paths
  only; the watcher batch no longer claims it cannot tell own writes from hand edits.
- `vault-search`: keyword index rebuilt in the background; no inline index build on search;
  embedder warmed at boot; "immediately searchable" restated per leg.
- `serve-single-owner`: the server accepts connections before boot indexing finishes.
- `owner-daemon-supervisor`: `unresponsive` state; respawn only on process exit.

## Impact

- Code: `services/watcher.py`, `core/write_scope.py` (own-write record),
  `services/reconciler.py` (`paths=`), `services/history_sync.py`, `services/search/index.py`,
  `services/retrieval.py`, `services/search/embed.py`, `app.py` (boot index moves out of
  `build_components`), `serve.py` (lifespan tasks), `services/graph_store.py` (in-place reset
  on index drift), `owner/daemon.py`, the menu bar's state mapping.
- Shelf: `anyembed` gains a thread-safe `warm()` (evolve, AGENTS.md §3).
- No MCP wire change, no error-code change, no data migration.
- Out of scope, next change: the store worker thread, the guard deadline and the `busy` code,
  create dedupe, query-bound cursors.

## Order

Lands before the binding chain: `unblock-the-loop` → `links-as-values` → `error-catalogue` →
`mcp-wire-v2`. Touches no file those changes' deltas define. The store-worker change (guard
deadline + `busy`) follows `error-catalogue`.
