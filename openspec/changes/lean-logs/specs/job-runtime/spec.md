## ADDED Requirements

### Requirement: job_status reports a run from the run-history store

`job_status` SHALL report the result of the most recent (or a named) job run:
status (success / failed / timed-out), duration, and any structured result or
error the job produced. The outcome of every run SHALL be persisted to a durable
run-history store (a SQLite file at `runs.sqlite`, one append-only row per run with
its name, status, duration, result/error, and UTC start / finish timestamps), so
`job_status` reflects runs that completed in an earlier `serve` process. The
in-memory last-run table is replaced by this store; the store is the single source
of truth read by both `job_status` and the scheduler's "is this job due" check. A
`runs.duckdb` left by an earlier store is not read; the owner deletes it on start
(store-lifecycle).

#### Scenario: status after a successful run

- **WHEN** a job completes successfully and `job_status` is called
- **THEN** it reports success with the run duration and the job's result

#### Scenario: status survives a serve restart

- **WHEN** a job ran in a prior `serve` process and `serve` is restarted
- **THEN** `job_status` for that job still reports the recorded outcome from the durable store

#### Scenario: each run appends a history row

- **WHEN** a job runs (via the scheduler or `admin run_job`)
- **THEN** a new row is appended to the run-history store with its status, duration, and timestamps

## REMOVED Requirements

### Requirement: job_status reports the outcome of a run

**Reason**: It required migrating `runs.duckdb`; that migration is dropped (lean-logs).
**Migration**: Replaced by "job_status reports a run from the run-history store", the same requirement without the migration.
