## Why

A vault keeps its own copies of the bundled jobs in `.a2kay/jobs/*.py`. After an upgrade that changed the
job context API, the copies stayed as they were: every Inbox drop failed, and `a2kay init --dry-run` said
"nothing to migrate" (a2kay-fk9u). Init migrated the ontology and the notes, never the jobs.

## What Changes

- `a2kay init` on an existing vault compares each bundled job's copy in `.a2kay/jobs/` with the one this
  a2kay ships. A copy that differs is reported by name; it is not overwritten, because a vault may edit its
  jobs and a copy that was edited cannot be told from one that went stale.
- `a2kay init --refresh-jobs` replaces the differing copies with the shipped ones.
- Both outputs say that a changed job invalidates job trust, and name the re-grant (`a2kay admin trust_vault`).
- `a2kay init --dry-run` lists the same jobs ("would change .a2kay/jobs/x.py" with `--refresh-jobs`).

## Capabilities

### Modified Capabilities

- `vault-layout`: init reports a job copy that differs from the shipped one, and refreshes it on request.

## Impact

- `src/a2kay/bootstrap/migrate.py`, `src/a2kay/app.py` (`init_vault`), `src/a2kay/__main__.py`.
- `tests/usecases/owner/make_a_folder_into_a_vault.feature`.
