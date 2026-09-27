## ADDED Requirements

### Requirement: A job declares the kinds it needs

A job's `__a2kay_job__` MAY list `kinds`. A job whose listed kinds are not all registered
SHALL NOT be scheduled or dispatched by a trigger, `run_job` SHALL refuse it with reason
`job_kinds_missing`, `admin.list_jobs` SHALL show the missing kinds, and `validate_vault`
SHALL report it as `job_kinds_missing` at `info` severity.

#### Scenario: A job whose kind is missing is skipped and reported

- **GIVEN** a trusted job declaring `kinds: ["note"]` on a vault with no `note` kind
- **WHEN** the scheduler ticks and the vault is validated
- **THEN** the job does not run, and `validate_vault` reports `job_kinds_missing` naming `note`
