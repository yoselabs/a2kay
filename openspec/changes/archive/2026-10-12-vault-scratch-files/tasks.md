## 1. Tests first

- [x] 1.1 `tests/usecases/owner/make_a_folder_into_a_vault.feature` (`@bug:a2kay-w9bm`): after
  `a2kay init` in a git repository, git ignores job bytecode and OS, editor and office scratch,
  and still tracks a note
- [x] 1.2 `tests/usecases/jobs/trust_the_vault_so_its_jobs_run.feature` (`@bug:a2kay-w9bm`): a
  scheduled run and a run by hand leave no `__pycache__` in the vault; after a restart no `.pyc`
  is in history

## 2. Implementation

- [x] 2.1 `core/layout.py`: the `.gitignore` region gains bytecode and scratch patterns
- [x] 2.2 `services/jobs/runner.py`: the job child runs with `PYTHONDONTWRITEBYTECODE=1`

## 3. Verify

- [x] 3.1 `openspec validate vault-scratch-files --strict`
- [x] 3.2 `uv run just check`
