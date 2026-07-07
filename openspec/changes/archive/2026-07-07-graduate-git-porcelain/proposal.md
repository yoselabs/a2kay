## Why

`extract-git-porcelain` lifted a2kay's git porcelain into an in-repo module with a test-enforced
boundary — the pre-graduation state. It was recorded as the #1 `packages/` graduation candidate, its only
a2kay coupling being `GitError`. With `anyllm`/`anyembed` graduated, git-porcelain earns the same move:
a pure, fail-loud git surface (preserving the user's credential/config fidelity) is substrate any
git-backed app wants.

## What Changes

- **Add the `git-porcelain` package** (`packages/git-porcelain/`) — the porcelain surface (`run_git`,
  `is_repo`, `sync_status`, `readiness`, `unmerged_paths`, `has_conflict_markers`, `show_stage`,
  `dirty_rels`, `has_upstream`, `merge_in_progress`) + its own `GitError` + the `_git_env` hardening.
  Zero deps, zero a2kay/a2kit coupling (AST-guarded).
- **a2kay's `sync.py` translates at the seam** — imports `git_porcelain`; all git *writes* go through a
  `_write` helper that maps the package's `GitError` → a2kay's typed `GitError` (so the error dispatcher
  keeps its `kind` mapping); control-flow catches target the package's `GitError`. The sync policy
  (conflict-as-node, sync-gate, mode) is unchanged.
- **Pin the boundary** in `vault-sync` (MODIFIED): raw git confined to the package; sync.py has no
  subprocess; the package is host-agnostic.

## Capabilities

### Modified Capabilities
- `vault-sync`: git porcelain now lives in the neutral `git_porcelain` package (was an in-repo module);
  a2kay translates its `GitError` at the seam.

## Impact

- **Code**: new `packages/git-porcelain/` (moved module → `__init__.py` + new `errors.py`); a2kay
  `sync.py` gains the `_write` translation helper and imports the package. `admin.py`/`discovery.py`
  unchanged (facade re-export). Behavior-preserving.
- **Tests**: porcelain surface tests move to the package (+ a host-agnostic AST guard); a2kay keeps
  `test_sync_boundary.py` (sync.py has no subprocess). `test_sync`/`test_sync_conflict` retargeted to
  the package's `GitError`.
- **The `_write` translation seam is the honest cost of a reusable package** — a thin a2kay wrapper so
  the package stays host-agnostic.
- **Deps**: `git-porcelain` (zero deps) added as a workspace member + allowlist + testpaths + typecheck.
- **Out of scope**: adopting a git library (rejected, verified); any sync behavior change.
