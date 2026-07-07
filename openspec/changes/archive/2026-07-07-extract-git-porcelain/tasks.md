## 1. New-module guard (TDD)

- [x] 1.1 Write `tests/services/test_git_porcelain.py` first (RED): on a real temp git repo, exercise
  `is_repo`, `run_git`, `sync_status`, `readiness(check_push=False)`, `dirty_rels`, `unmerged_paths`,
  `has_conflict_markers`. Watch it fail (no module yet).
- [x] 1.2 Write the boundary test (RED then GREEN once the module lands): assert `services/sync.py`
  source contains no `subprocess` call, and `services/git_porcelain.py` imports no `EntityType` /
  `GraphStore` / validation types (AST/source scan, mirroring `test_no_a2kay_dependency`).

## 2. Extract the porcelain

- [x] 2.1 Create `src/a2kay/services/git_porcelain.py` with the pure git surface (`run_git`, `_git_env`,
  `is_repo`, `has_upstream`, `merge_in_progress`, `sync_status`, `readiness`, `unmerged_paths`,
  `has_conflict_markers`, `show_stage`, `dirty_rels`) + `_GIT`. `_git_env` stays module-private; the
  `_has_upstream`/`_merge_in_progress`/`_show_stage`/`_dirty_rels` names lose the underscore (they are the
  module's API now). Watch the new-module test go green.

## 3. Slim sync.py to the policy

- [x] 3.1 Rewrite `sync.py`: import the porcelain from `git_porcelain`; drop the moved bodies; keep
  `synchronize`, `_run_gate`, `_push_with_retry`, `path_to_node`, `_classify_conflicts`, `_dirty_nodes`,
  `_dirty_entity_paths`, `current_mode`, `_default_message`. Update internal call sites to the new names.
- [x] 3.2 Re-export the porcelain names external callers use (`readiness`, `run_git`, `is_repo`,
  `sync_status`, `unmerged_paths`) so `admin.py`/`discovery.py`/`test_sync.py` keep working; update
  `__all__`.
- [x] 3.3 Update `test_sync_conflict.py`: `sync._merge_in_progress` → `git_porcelain.merge_in_progress`.

## 4. Verify

- [x] 4.1 `make check` green — the existing `test_sync.py` + `test_sync_conflict.py` are the
  behavior-preserving regression guard; the new tests cover the module + boundary.
- [x] 4.2 `openspec validate extract-git-porcelain --strict`.
- [x] 4.3 Note in the primitive-shelf ledger / strategy: `git-sync` extracted (BUILD held). It is an
  in-repo T1 module (one consumer); graduates to `packages/` only on a real second consumer.
