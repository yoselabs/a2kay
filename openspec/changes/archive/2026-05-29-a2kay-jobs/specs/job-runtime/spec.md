## ADDED Requirements

### Requirement: Jobs are single-file scripts with declared metadata

A job SHALL be a single Python file at `.a2kay/jobs/<name>.py` carrying a
module-level `__a2kay_job__` dict (keys: `name`, `schedule`, `triggers`, `needs`,
`llm_model`, `timeout_seconds`, `writes`) and a `run(ctx)` entrypoint. Jobs
travel with the vault under `.a2kay/` (ADR 0014). v0.1 jobs execute under
a2kay's own Python environment and may import only that environment plus the
standard library (no per-job dependency isolation — this revises ADR 0018's
`uv run --script` mechanism).

#### Scenario: a well-formed job is recognized

- **WHEN** `.a2kay/jobs/summary.py` defines `__a2kay_job__` and `run(ctx)`
- **THEN** the runtime recognizes it as a job named per its metadata
- **AND** its declared `needs`, `timeout_seconds`, and `writes` are available

#### Scenario: a malformed job is reported, not crashed

- **WHEN** a `.a2kay/jobs/*.py` file lacks `__a2kay_job__` or `run`
- **THEN** discovery marks it invalid with a reason
- **AND** other valid jobs remain listable

### Requirement: Job discovery reads metadata without executing code

`list_jobs` SHALL enumerate `.a2kay/jobs/*.py` and extract each job's metadata by
**static AST parse**, never by importing or executing the file. This holds even
for untrusted vaults so an operator can review what jobs exist before granting
trust.

#### Scenario: metadata is read from an untrusted vault

- **WHEN** the vault is not trusted and `list_jobs` is called
- **THEN** each job's `__a2kay_job__` metadata is returned
- **AND** no job module is imported or executed

#### Scenario: a job that runs code at import time is not executed during listing

- **WHEN** a job file has top-level side-effecting code and `list_jobs` is called
- **THEN** that code does not run

### Requirement: The runner executes a trusted job as a subprocess with an in-process ctx

`run_job` SHALL execute a trusted job by spawning a subprocess under a2kay's own
interpreter (`sys.executable -m a2kay.jobsdk <job>`), so a2kay is importable
without a separate dependency-resolution step. Inside the subprocess an
**in-process harness** builds the a2kay app for the target instance/vault and
invokes the job's `run(ctx)` with a `ctx` exposing the validated read/write
surface and, when `needs` includes `llm`, `ctx.llm`. All reads/writes performed
via `ctx` go through the same validation and activity logging as interactive
verbs. The runner SHALL enforce `timeout_seconds` (killing the subprocess on
overrun) and capture the job's JSON result from stdout.

#### Scenario: a trusted job runs and its writes are validated

- **WHEN** a trusted job calls `ctx.write(...)` to create an entity
- **THEN** the entity is created through the normal validation path
- **AND** the run records an activity/audit entry

#### Scenario: an over-time job is killed

- **WHEN** a job exceeds its `timeout_seconds`
- **THEN** the subprocess is terminated
- **AND** `job_status` reports the run as timed-out, not successful

#### Scenario: a job that errors reports failure with its message

- **WHEN** a job's `run(ctx)` raises
- **THEN** `run_job` returns a failed result carrying the error
- **AND** the failure does not corrupt the vault or graph

### Requirement: job_status reports the outcome of a run

`job_status` SHALL report the result of the most recent (or a named) job run:
status (success / failed / timed-out), duration, and any structured result or
error the job produced.

#### Scenario: status after a successful run

- **WHEN** a job completes successfully and `job_status` is called
- **THEN** it reports success with the run duration and the job's result
