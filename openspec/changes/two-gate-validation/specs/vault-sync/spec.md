## ADDED Requirements

### Requirement: sync validates staged nodes before commit and blocks new violations

The system SHALL, in `full` mode before committing, run the validation gate over the dirty entity nodes it is about to commit. If any node has a **new** block-severity violation (one not grandfathered by the ratchet baseline), `synchronize` SHALL raise a typed `SyncValidationError` listing the offending `(path, check)` pairs and SHALL commit nothing, leaving the working tree untouched. There SHALL be **no** force, bypass, or `--no-verify` parameter on `synchronize` for the gate; the only way to accept a violation is to fix the node or edit the baseline. A sync with no new violations proceeds to commit, pull, reconcile, and push unchanged. The gate SHALL NOT run in `off` or `pull-only` modes (they never commit), and reads are never gated.

#### Scenario: Out-of-band edit with a new violation blocks the commit

- **GIVEN** `sync_mode = full` and a node edited out-of-band into a block-severity violation not in the baseline
- **WHEN** `synchronize` runs
- **THEN** it raises `SyncValidationError` naming that node and check
- **AND** nothing is committed or pushed

#### Scenario: A grandfathered violation does not block

- **GIVEN** `sync_mode = full` and a dirty node whose only block-severity violation is listed in `.a2kay/validation-baseline.yml`
- **WHEN** `synchronize` runs
- **THEN** the gate reports no new violations and the commit proceeds

#### Scenario: No force path exists

- **GIVEN** a sync blocked by a new violation
- **WHEN** the operator looks for a bypass
- **THEN** `synchronize` exposes no force/bypass parameter for the gate; the node must be fixed or the baseline edited

### Requirement: A pre-commit hook can enforce the gate on out-of-band commits

The system SHALL provide a CLI-only `admin.install_precommit_hook` operation that installs a `.git/hooks/pre-commit` hook running the validation gate over the staged files and exiting non-zero on a new block-severity violation, so a `git commit` made outside `synchronize` is also caught locally. The hook SHALL be installed only by this explicit operator action; a2kay SHALL NOT write into `.git/` implicitly.

#### Scenario: Installed hook rejects a staged new violation

- **GIVEN** the pre-commit hook is installed
- **AND** a file staged with a new block-severity violation
- **WHEN** `git commit` runs
- **THEN** the hook exits non-zero and the commit is aborted
