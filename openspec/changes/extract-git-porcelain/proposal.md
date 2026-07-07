## Why

`services/sync.py` mixes two concerns: ~90 lines of **git porcelain** (shell out to the git binary,
parse porcelain output, read index stages) and the **a2kay sync policy** (the `synchronize` composite,
the sync-gate, conflict-as-node classification, mode policy). The porcelain is substrate scar tissue —
git string handling a2kay's domain would rather not see — smeared through the module that also owns the
product logic.

This is the `git-sync` seam from the micro-software strategy (`add-micro-software-strategy` design §3),
verdict **BUILD·simplify**, confirmed by the task 2.2 live build-vs-adopt cross-check: pygit2/dulwich
bypass the user's git credential helper + SSH agent (forcing a2kay to reimplement auth it gets free from
the binary), and GitPython is a maintenance-mode subprocess wrapper that hangs on credential-helper repos.
So a2kay **keeps shelling to the git binary** — the win is isolating that porcelain in one module, not
adopting a library.

## What Changes

- **Add `services/git_porcelain.py`** — the pure git surface: `run_git`, `is_repo`, `has_upstream`,
  `merge_in_progress`, `sync_status`, `readiness`, `unmerged_paths`, `has_conflict_markers`, `show_stage`,
  `dirty_rels`, and the `_git_env` hardening (`GIT_TERMINAL_PROMPT=0`, `GIT_SSH_COMMAND=BatchMode`).
  Every function takes a vault path + git args and returns git data — no schemas, no graph, no nodes.
- **Keep `sync.py` as the sync policy** — `synchronize`, `_run_gate`, `_push_with_retry`, `path_to_node`,
  `_classify_conflicts`, `_dirty_nodes`/`_dirty_entity_paths`, `current_mode`, `_default_message` — now
  calling the porcelain module instead of inlining git. `sync.py` re-exports the porcelain names its
  external callers already use (`readiness`, `run_git`, `is_repo`, `sync_status`, `unmerged_paths`) so
  routers/tests keep working.
- **Pin the boundary** in `vault-sync`: raw git access is confined to the porcelain module; the policy
  module invokes no git binary directly; the porcelain module carries no a2kay-domain coupling. Backed by
  an AST/source test (mirroring the convert-md zero-import guard).

## Capabilities

### Modified Capabilities
- `vault-sync`: adds the internal-structure invariant — git porcelain isolated in one module, sync policy
  free of raw git, porcelain free of a2kay-domain types.

## Impact

- **Code**: new `services/git_porcelain.py`; `sync.py` loses the porcelain bodies (~90 lines) and imports
  them. `admin.py`/`discovery.py` unchanged (facade re-export). Behavior-preserving.
- **Tests**: new `tests/services/test_git_porcelain.py` (porcelain surface on a real temp repo) + a
  boundary test (sync.py has no `subprocess`; git_porcelain imports no domain types). `test_sync.py`
  unchanged (re-exports keep `sync.run_git`/etc. working); `test_sync_conflict.py` updates one line
  (`sync._merge_in_progress` → `git_porcelain.merge_in_progress`, a rename).
- **Dependencies**: none.
- **Boundary details (from the cross-check)**: `_git_env` hardening stays *inside* the porcelain (it is
  the git-fidelity contract, not a2kay policy); conflict-stage **reading** (`show :2:`/`:3:`) is porcelain,
  conflict-stage **interpretation** (mapping to ours/theirs on a node) stays a2kay's `_classify_conflicts`.
- **Out of scope**: adopting a git library (rejected, verified); changing any sync behavior; renaming the
  `sync` MCP verb.
