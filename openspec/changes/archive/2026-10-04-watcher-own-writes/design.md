## Context

`unblock-the-loop` (draft) D1/D2 designed this; the spike built it and measured it. State
before: `services/watcher.py` ran `admin_router.reconcile()` on every debounced entity burst,
and `reconciler.scan` hashed every indexable file synchronously. `IndexSet.apply` already
re-derived only the paths it was given; only the scan in front of it was O(vault).

## Decisions

### D1. Scoped reconcile is the fix; dropping own writes is on top

With `paths`, `scan` looks only at those vault-relative paths and their nodes
(`nodes_at_paths`, no `all_nodes`): on disk and placed with no node → `created`; hash differs →
`modified`; on disk and unplaced → `orphan`; gone with a node → `deleted`; gone with no node →
nothing. A path naming a folder expands to the `.md` files under it (walked through
`iter_indexable`, so exclusions apply) and the nodes under it; a gone path with no exact node
expands to the nodes under it (folder delete). A file-backed node wins over a derived node on
the same path. The post-apply event lookup uses `nodes_at_paths(created + modified)` even on a
full reconcile.

Scoping alone removes the O(vault) cost: an own write's path hashes equal to its node. The
own-write record removes even that one read and the reconcile call.

### D2. The filter runs inside the write scope

A burst can arrive before the write's scope exits (a slow commit). Filtering then would miss
the record, and a scoped reconcile racing a half-finished write could publish a second event.
So the watcher enters the write scope first: the write finishes and records, then the filter,
the scoped reconcile, the hand-edit stamps and the batch commit run in that one scope. The
scope records still under the guard, before the history commit.

### D3. Records by content, expiring

`OwnWrites` maps a vault-relative path to the sha256 of its bytes and a monotonic time. A hand
edit changes the bytes, so it never matches; a record also expires after 30 s and is used up
when matched. Absolute paths some writers report are made vault-relative; one outside the vault
is skipped. Recording is best-effort: an `OSError` costs one scoped reconcile, no more.

### D4. Reconcile stays on the loop

Scoped, it costs about one file read per path (5.8 ms for one hand-edited path, against 8.9 s
for a full scan of the same vault). Moving it to a thread would put DuckDB on a second thread
(ADR-0029).

## Measurements (spike, 6,000-entity fictional fixture, 10 creates 2.5 s apart, reader every 200 ms)

| run | load | create median | create max | reconciles | max loop block |
|---|---|---|---|---|---|
| before, pair 1 | 13.5 | 18.2 s | 87.7 s | 10 full (5.9–86.7 s) | 86.7 s |
| after, pair 1 | 21.6 | 0.83 s | 4.6 s | 0 | 0.12 s |
| before, pair 2 | 7.3 | 7.7 s | 7.9 s | 10 full (6.4–7.7 s) | 7.7 s |
| after, pair 2 | 7.8 | 0.34 s | 0.58 s | 0 | 0.09 s |

Each before/after pair ran back to back on a shared, noisy machine; absolute numbers move 10x
with load, the ratio holds in both pairs. Boot to port bound was unchanged (52–71 s on that
vault): a warm boot re-reads and parses every file in `iter_stored`. Bind-first stays in
`unblock-the-loop`.

## Risks / gaps

- No test covers "a burst arrives before the write's scope exits"; the ordering holds by
  construction (D2).
- No `admin.reconcile_paths` audit row (the draft wanted one with the path count).
- `HistorySync` still runs the full `reconcile` after a merge and holds the guard across fetch:
  left to `unblock-the-loop`.
- The full reconcile's post-apply lookup is an `IN` list as long as the divergence (the whole
  vault on a first reconcile over an empty graph). Not measured at that size.
