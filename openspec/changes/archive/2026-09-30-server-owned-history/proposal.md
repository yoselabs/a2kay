## Why

The consumer (an agent over MCP) sees entities, fields, links and types; files and git are
storage behind the scenes. Today nothing commits a write: history exists only when someone
calls `sync`, which is off by default, runs `add -A` over the whole tree, pulls and merges at
runtime, and hands merge conflicts to the agent as marker-corrupted files. Credentials were
committed and pushed that way and had to be purged on 2026-09-28. The owner wants every change
in history automatically, nothing removed without a trace, a private GitHub remote kept, and
auto-commit that can never re-add a secret.

## What Changes

- **New: every write is a commit.** One `WriteScope` (guard + history + touched-path collector)
  is the only critical section; every vault writer enters it. The outermost scope commits
  exactly the paths it touched on exit — one commit per verb call. `@serialized_write` is
  deleted; ontology writes take the scope too.
- **New: history port.** `History` protocol (`record`, `record_all`, `log`, `read_at`, `dirty`,
  `degraded`) with `GitHistory` and `NullHistory` adapters, wired once in `app.py`. New git
  primitives (`commit_paths`, `log_grep`, `show_at`) are promoted to the `git_porcelain` shelf
  package.
- **New: commit trailers.** `A2kay-Entity`, `A2kay-Principal`, `A2kay-Trace`, `A2kay-Path` on a
  move, `A2kay-Job-Run` on a job run. Author = principal, committer = `a2kay`.
- **New: trace id before the verb.** `@audited` mints the trace id and resolves the principal
  before the verb runs and publishes both in a context variable; the audit row, the commit
  trailers and change events read the same value. One principal resolver: `job:<name>` from
  the spoke lease, `mcp:<client>` on MCP, `cli` otherwise.
- **New: batches where they help.** The watcher commits out-of-band edits as debounced
  "external edit" batches; migration and resync wrap their loops in one commit; a daily
  workspace sweep commits the rest of the tree under 1 MiB.
- **New: refuse-list.** Staging never adds `.env*`, `.envrc`, `*secret*`, `*token*`,
  `credentials*`, `*.pem`, `*.key`, `id_rsa*`; a refused path raises an operator alert.
- **New: file is truth, commit is best-effort.** A commit failure never fails the verb; after
  retries history is marked degraded. Boot turns a dirty tree into one recovery commit.
- **New: deletion is a commit.** `remove()` deletes the note and its attachments directory
  and commits the removal; history and the remote keep the content. No trash folder.
- **New: the server syncs with the remote.** A serve service pushes ~30 s after the last
  commit, and at start and every ~10 min fetches and merges what the remote has
  (fast-forward, or a merge commit when both sides moved), re-indexes it and pushes.
  Alerts show in the menu bar.
- **New: a merge conflict locks the knowledge base.** Every verb refuses until the conflict is
  resolved in the vault folder (by hand or by an AI with file access) and `a2kay sync` is run.
- **New: `a2kay sync` and the menu bar's "Sync now"** run one sync immediately; `a2kay admin
  history_status|history_push` report and push. None of them is on MCP or HTTP.
- **BREAKING:** the `sync` tool leaves MCP and HTTP; `admin.synchronize`, `A2KAY_SYNC_MODE`,
  pull-only mode, the conflict-as-node flow and `admin.install_precommit_hook` are deleted. One
  setting replaces them: `history.remote: auto|off`.
- **BREAKING:** `intro` loses its sync element.

## Capabilities

### New Capabilities

- `vault-history`: the history port — write scope, commit rules, staging, trailers,
  refuse-list, recovery, deletion, syncing with the remote, the conflict lock and the
  operator CLI.

### Modified Capabilities

- `vault-sync`: the sync composite, its modes, conflict flow, gate and pre-commit hook are
  removed; readiness, derived-artifact exclusion and porcelain confinement are restated for
  history.
- `discovery-handshake`: `intro` no longer carries a sync element.
- `mcp-surface`: `sync` leaves the MCP tool set (thirteen tools become twelve).
- `audit-log`: the trace id and principal exist before the verb runs; entries carry the
  session id beside the resolved principal.
- `serve-single-owner`: per-request principal is the resolved principal plus the session id.
- `owner-daemon-supervisor`: the menu bar shows history alerts.
- `vault-layout`: the generated `.gitignore` covers temps and conflict siblings; the sync-mode
  gate is gone; history names files through the file storage.
- `layer-contract`: documentation states that a2kay commits every write; the operator-work
  scenario about sync is replaced.
- `surface-reconciler`: the watcher's debounced batch is also a history commit.

## Impact

- Code: new `services/history.py`, `core/write_scope.py` (replacing `core/write_guard.py`'s
  decorator), `services/history_sync.py`, `cli` history verbs and `a2kay sync`; `services/sync.py`,
  `cli/precommit.py` and their wire models deleted; `services/audit_middleware.py`,
  `services/files/store.py`, `services/ontology_store.py`, `services/feedback_store.py`,
  `services/watcher.py`, `serve.py`, `app.py`, `menubar/state_view.py`, `core/layout.py`.
- Shelf: `git-porcelain` gains `commit_paths`, `log_grep`, `show_at`, `merge`, `finish_merge`
  and a new tag.
- Wire: `SyncResult`, `SyncNodeRef`, `SyncSection`, `PrecommitHookResult` removed; `Intro.sync`
  removed; `HealthResult` git fields move under a history block; `HistorySyncResult` added.
- Operator: the owner's vault (~550 modified, ~3150 untracked files) gets a boot recovery
  commit and a first workspace sweep; the remote should move to an SSH deploy key.
- New ADR 0040.

## Order

Depends on nothing (first); followed by `attachments-behind-a-blob-store`. Binding implement/archive order: 1 `server-owned-history` → 2 `attachments-behind-a-blob-store` → vault migration → 3 `entity-is-fields-and-meta` → 4 `links-as-values` → 5 `error-catalogue` → 6 `mcp-wire-v2`.
