## MODIFIED Requirements

### Requirement: A commit failure never fails the write

The file write SHALL be the source of truth and the commit SHALL be best-effort. A failed
commit SHALL NOT fail the verb that wrote the file. Every a2kay step that writes the vault's
repository — commits, the dirty-tree batches with their `git status`, a sync's merge, LFS
checkout and finish — SHALL hold one git write lock per repository: a thread lock within the
process and an exclusive `flock` on a file in the git directory across processes, so a2kay's
own writers wait for each other instead of meeting on `index.lock`. History SHALL retry a
failed commit three times with backoff, then log the failure, mark history `degraded` and
queue the commit; the queued paths SHALL be reported as `pending`, and the next commit SHALL
make them first, under their own label, except a path a later change touched again, which
goes with that change. History SHALL stay `degraded` while a commit is queued. History SHALL
NOT delete a stale `index.lock`. Commits SHALL run off the event loop while the write scope is
held. Server commits SHALL skip client-side hooks.

#### Scenario: A locked index degrades history, not the write

- **GIVEN** a vault repository whose `.git/index.lock` is held by another process
- **WHEN** `update` changes company "Fabrikam"
- **THEN** the verb succeeds and the file carries the change
- **AND** after three failed attempts history is `degraded`, the lock file still exists, the
  file is uncommitted and listed as `pending`

#### Scenario: The next commit makes the queued one first

- **GIVEN** an `update` of company "Fabrikam" whose commit was given up on a held `index.lock`
- **WHEN** the lock is gone and the agent creates company "Contoso"
- **THEN** the Fabrikam change is committed under its own label, then the Contoso one
- **AND** history is not `degraded` and the tree is clean

#### Scenario: A watcher batch beside a verb loses nothing

- **GIVEN** the watcher's batch running `git status` while a verb commits
- **WHEN** both finish
- **THEN** both are committed and history is not `degraded`

#### Scenario: A repository hook cannot block a server commit

- **GIVEN** a `.git/hooks/pre-commit` that always exits non-zero
- **WHEN** a verb writes
- **THEN** the commit is created
