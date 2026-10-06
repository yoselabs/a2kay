## Why

A file edited or deleted while no server ran (a hand edit, a `git pull`, another tool) kept its
old search chunks forever. The boot pass re-indexed only the graph (`index_vault(changed_only=True)`
in `_first_light`), which refreshed the node's content hash; every later reconcile compared against
that hash, found nothing to do, and never told search. The chunks stayed stale until a full
search rebuild (bead a2kay-i777).

## What Changes

- **Boot catch-up is a reconcile through every derived model.** `_first_light` runs the same
  `reconcile` the watcher and `admin.reconcile` run, over an `IndexSet` holding the graph and
  search, so a changed or deleted file reaches both. The cost is the same full scan the boot
  pass already paid.
- **A search never built is left out** of that catch-up: its first build reads the whole vault
  anyway.
- The corruption path is unchanged: a damaged graph is set aside and fully re-indexed.

## Capabilities

### Modified Capabilities

- `surface-reconciler`: boot catch-up refreshes every derived model, not only the graph.

## Impact

- `src/a2kay/app.py` (`_first_light`), `tests/test_boot_catches_up_search.py`.
