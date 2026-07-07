## 1. The git-porcelain package

- [x] 1.1 `packages/git-porcelain/` — pyproject (zero deps), README, `src/git_porcelain/__init__.py`
  (moved porcelain) + `errors.py` (own `GitError`); `__init__` re-imports `GitError`. No a2kay/a2kit.
- [x] 1.2 Porcelain surface tests → `tests/test_porcelain.py` (retargeted to `git_porcelain`) +
  host-agnostic AST guard.

## 2. a2kay seam (error translation)

- [x] 2.1 `sync.py` — `import git_porcelain as git`; add `_write(vault, *args)` translating the
  package's `GitError` → a2kay `GitError`; route all git writes (add/commit/pull/push) through it;
  control-flow catches target `git.GitError`/the translated a2kay `GitError`. Sync policy unchanged.
- [x] 2.2 a2kay `tests/services/test_sync_boundary.py` (sync.py has no subprocess); retarget
  `test_sync`/`test_sync_conflict` to `git_porcelain.GitError` / `git_porcelain.merge_in_progress`.

## 3. Workspace wiring

- [x] 3.1 root `pyproject.toml`: add `git-porcelain` dep + workspace source + testpaths; Makefile
  typecheck += `packages/git-porcelain/src`; `policies/data.json` allowlist adds `git-porcelain`.

## 4. Verify

- [x] 4.1 `make check` green — `test_sync`/`test_sync_conflict` (real repos) are the behavior guard.
- [x] 4.2 `openspec validate graduate-git-porcelain --strict`.
- [x] 4.3 Strategy: mark `git_porcelain` graduated (packages/) in the graduation map.
