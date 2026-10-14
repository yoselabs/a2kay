## ADDED Requirements

### Requirement: Init reports a job copy that differs from the shipped one

`a2kay init` on an existing vault SHALL compare each bundled job's copy in `.a2kay/jobs/` with the job
this a2kay ships, and SHALL name every copy that differs, with a sentence that a changed job invalidates
job trust and that it is re-granted with `a2kay admin trust_vault`. It SHALL NOT overwrite a copy unless
asked with `--refresh-jobs`, which replaces each differing copy with the shipped job. A bundled job the
vault does not hold, and a job file that is not a bundled job, SHALL be left alone. `--dry-run` SHALL list
the same jobs and write nothing.

#### Scenario: a stale copy is reported and left alone

- **GIVEN** a vault whose `.a2kay/jobs/adopt_inbox.py` differs from the shipped job
- **WHEN** the owner runs `a2kay init`
- **THEN** the output names `adopt_inbox` and `a2kay admin trust_vault`
- **AND** the file is unchanged

#### Scenario: --refresh-jobs replaces it

- **WHEN** the owner runs `a2kay init --refresh-jobs`
- **THEN** the file equals the shipped job
- **AND** a second `a2kay init` names no job
