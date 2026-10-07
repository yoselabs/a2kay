## Why

A start answered 30–100 s after launch, and a client that connected meanwhile got
`ECONNREFUSED`: every reviewer agent saw it, and a Claude Code session that starts during that
window has no knowledge base for the whole session.

Measured on the owner's vault (7,388 files, 2026-10-07), on a copy of its derived stores:

| step | time |
|---|---|
| `build_components`, whole | 82 s (profiled), 20 s (warm file cache, unprofiled) |
| list every file | 1.0 s |
| size and modified time of every file | 0.04 s |
| read every file's bytes (95 MB) | 1.4 s |
| read and parse every file | 41.7 s, ~95% of it in ruamel.yaml |
| refresh the derived models after the scan | 0.15 s |

The boot catch-up (`reconciler.scan`) parses every file because the graph's `content_hash` is
a hash of the parsed canonical form; nothing cheaper says a file is unchanged. Boot history
sync already runs as a service after the port binds, so it is not part of the start.

Two smaller problems from the first draft stand:

- History sync holds the process-wide write scope across `git fetch` (timeout 120 s) and
  `git lfs fetch` (timeout 600 s). Every writer waits on the network.
- The supervisor respawns a daemon whose probe fails even when the process is alive. The
  second child can only lose the owner lock, and the respawn rotates `daemon.log` under the
  running child.

Dropped from the first draft: the keyword-index refresher. It answered a DuckDB FTS rebuild
of ~10 s per search after a write; search now runs on SQLite FTS5, which updates per row.
Bind-before-catch-up moves to a follow-up: with the fingerprint, catch-up costs ~1–2 s plus
the parse of what actually changed, and it is measured again before anything is built.

## What Changes

- The graph records each indexed file's size and modified time (`file_stamp`), taken just
  before the file is read. The catch-up scan opens only files whose stamp moved, files with no
  node, and files with no stamp. A file rewritten with the same bytes (a checkout, a stash
  round trip) is parsed once and its new stamp recorded.
- `file_stamp` is created on every open, outside `SCHEMA_VERSION`: an existing graph keeps its
  nodes, and the first start after the upgrade parses every file once, as today.
- History sync runs `git fetch` and `git lfs fetch` outside the write scope. The scope covers
  only the local steps: commit the hand edits, merge, fill LFS pointers. The re-index after a
  merge is the fingerprinted scan, so it parses only what the merge rewrote.
- The supervisor gains an `unresponsive` state: a live child whose probe fails is never
  respawned. Respawn happens only after the process exits.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `graph-index`: the catch-up scan skips files whose size and modified time are unchanged.
- `vault-history`: sync does network I/O outside the write scope; the re-index after a merge
  parses only the files the merge rewrote.
- `owner-daemon-supervisor`: `unresponsive` state; respawn only on process exit.

## Impact

- Code: `services/files/walk.py` (stamp taken before the read), `services/graph_store.py` and
  `graph_store_schema.py` (`file_stamp`), `services/graph_indexer.py` (records stamps),
  `services/indexes.py` (drops stamps of removed files), `services/reconciler.py` (skips by
  stamp), `services/history_sync.py`, `owner/daemon.py`, the menu bar's state mapping.
- No MCP wire change, no error-code change, no data migration, no shelf change.
- Known limit: an edit that keeps a file's size and restores its old modified time (`cp -p`,
  `rsync -t` of other content) is not seen until the file changes again. A background check of
  raw-byte hashes after start would close it; tracked separately, not built here.
