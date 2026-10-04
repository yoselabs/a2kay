## Why

After every a2kay write the fs-watcher saw its own file change and ran a full-vault `reconcile`
on the event loop: it walked and hashed every indexable file inside an `async def`. On the
owner's 7.4k-file vault that took 20–71 s (`docs/research/mcp-feedback/07-reliability.md`); the
write's latency equalled it, every session on the shared daemon stalled with it, and clients
timed out on writes that had already committed. The watcher's docstring called the cost of an
own write "worst case: a redundant scan".

A spike measured it on a 6,000-entity fixture: every create triggered one full reconcile that
blocked the loop for 6–87 s. With own writes dropped and the reconcile scoped to the burst's
paths: no reconcile for own writes, create 0.3–0.8 s median, longest loop block 0.09–0.12 s.

## What Changes

- The write scope records, when its outermost scope exits and still under the guard, each path
  it touched with the sha256 of its bytes (`None` when removed). Records are used up when
  matched and expire after 30 s.
- The watcher, for an entity burst, enters the write scope ("external edit", principal `fs`),
  drops each path whose bytes still match an own-write record, and reconciles only the paths
  left. A burst left empty runs no reconcile.
- `reconciler.scan`/`reconcile` take `paths=`; `None` keeps the full scan (boot catch-up,
  `admin.reconcile`). A folder path expands to the files under it, or, when gone, to the nodes
  indexed under it.
- `AdminRouter.reconcile_paths(paths)`: not a verb, on no surface, same events as `reconcile`.
- The batch commit still runs on every burst. Ontology edits still run a full `reindex`.

## Capabilities

### New Capabilities

### Modified Capabilities
- `surface-reconciler`: the watcher drops own writes and reconciles only a burst's paths.
- `vault-history`: the watcher batch runs on every burst, own-write bursts included; the claim
  that the watcher need not tell own writes from hand edits is restated.

## Impact

- New `core/own_writes.py`; `core/write_scope.py` (`WriteScope(vault=)`, records on exit);
  `app.py` passes the vault root; `services/reconciler.py` (`paths=`); `services/graph_store.py`
  (`nodes_under`); `routers/admin.py` (`reconcile_paths`); `services/watcher.py`.
- No wire change. This ships the watcher part of the `unblock-the-loop` draft (its D1, D2); the
  draft keeps the rest.
