## 1. Tests first

- [x] 1.1 `scan(paths=...)` reports created, modified and deleted for the given paths only; a changed file outside the burst is not reported
- [x] 1.2 A scoped reconcile of a removed folder prunes every node under it
- [x] 1.3 Watcher e2e: an own create runs no reconcile and publishes one `created` event, while the batch commit still runs
- [x] 1.4 Watcher e2e: a hand edit reconciles only its own path, never a full scan

## 2. Implementation

- [x] 2.1 `core/own_writes.py`: `OwnWrites` (record, matches, 30 s expiry), `digest`
- [x] 2.2 `WriteScope(vault=)` records touched paths on outermost exit, under the guard, before the commit; `app.py` passes the vault root
- [x] 2.3 `reconciler.scan`/`reconcile` take `paths=`; folder expansion; `GraphStore.nodes_under`
- [x] 2.4 `AdminRouter.reconcile_paths`, on no surface, same events as `reconcile`
- [x] 2.5 Watcher: enter the scope, drop own writes, `reconcile_paths` the rest, stamp hand edits, batch commit on every burst; module docstring rewritten
- [x] 2.6 `make check` green; `openspec validate watcher-own-writes --strict`
