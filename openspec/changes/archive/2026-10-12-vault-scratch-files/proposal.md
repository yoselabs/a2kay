## Why

A trusted vault commits its jobs' Python bytecode into history (a2kay-w9bm). A job runs as
`python -m a2kay.jobsdk <job.py>`, which imports the job file, so Python writes
`.a2kay/jobs/__pycache__/<job>.cpython-312.pyc` beside it. The vault's `.gitignore` does not
cover bytecode, and boot recovery treats everything under `.a2kay/` as config the owner edited,
so the next server start commits four binary files as "recovered: uncommitted changes found at
startup". Measured 2026-10-12 with a real `a2kay serve` on a throwaway vault. The scenarios miss
it: they remove the shipped jobs and never restart a trusted server.

The same gap admits the scratch files the owner's own tools leave in a vault: an office lock
file beside an open attachment (`~$deck.pptx`, `.~lock.deck.pptx#`), an editor's swap or
backup file, the macOS and Windows folder files. The workspace sweep commits each of them.

## What Changes

- The job process runs with `PYTHONDONTWRITEBYTECODE=1`, so a job run writes nothing into
  the vault but what the job writes through its ctx. This holds for vaults whose `.gitignore`
  predates this change.
- The managed `.gitignore` region also ignores Python bytecode (`__pycache__/`, `*.py[cod]`),
  the operating systems' folder files (`._*`, `Thumbs.db`, `desktop.ini`; `.DS_Store` is there
  already) and editor and office scratch (`*.swp`, `*~`, `~$*`, `.~lock.*#`). An existing vault
  gets them the next time the owner runs `a2kay init`, as before.

## Capabilities

### Modified Capabilities

- `vault-layout`: the `.gitignore` region names bytecode and OS, editor and office scratch.
- `job-runtime`: the job subprocess writes no bytecode.

## Impact

- `src/a2kay/core/layout.py` (the region), `src/a2kay/services/jobs/runner.py` (the child env).
- `tests/usecases/owner/make_a_folder_into_a_vault.feature`,
  `tests/usecases/jobs/trust_the_vault_so_its_jobs_run.feature`.
- Already-committed bytecode stays in a vault's history; the owner removes it with
  `git rm -r --cached .a2kay/jobs/__pycache__` once, after `a2kay init`.
