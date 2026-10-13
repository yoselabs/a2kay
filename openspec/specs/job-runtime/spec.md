# job-runtime Specification

## Purpose
Jobs are single-file scripts with declared metadata, so discovery can read what a job is and when it wants to run without executing any of its code. The runner executes a trusted job as a subprocess under resource limits, handing it an in-process `ctx` for a2kay's own verbs; under `serve`, a loopback spawner runs jobs against the live server under a minted lease. `job_status` reports the outcome of a run.

## Requirements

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
in-process harness invokes the job's `run(ctx)` — or `run(ctx, args)` when the
job's `run` declares a second parameter — with a `ctx` exposing the validated
read/write surface and, when `needs` includes `llm`, `ctx.llm`.

`run_job(name, args=None)` SHALL accept an optional arguments value. When
provided, `args` MUST be a JSON object and its serialized form MUST NOT exceed
the argument size cap; a non-object or oversized payload SHALL be refused with a
typed error **before** the subprocess is spawned. The runner SHALL pass the
arguments to the child over the child's **stdin** as JSON (never the environment
or argv), and the harness SHALL read them once before building `ctx`. A job
whose `run` takes only `ctx` SHALL be called `run(ctx)` unchanged; a job whose
`run` accepts a second parameter SHALL be called `run(ctx, args)` with the parsed
object (or `{}` when none was sent).

The `ctx` SHALL be **dual-mode**, selected by the subprocess environment:

- **DirectCtx (default, standalone).** With no spoke coordinates in the
  environment, the harness builds the a2kay app in-process (`build_components`)
  and `ctx` drives the routers directly. Only a caller that holds no owner lock
  takes this path: `admin run_job` from the CLI runs in the process that owns the
  vault (the server, or the CLI itself when no server runs), so it spawns the job
  looped back over that process's spoke (the CLI opens one for the run) and the
  child never meets the owner lock.
- **LoopbackCtx (under a live serve).** When `A2KAY_SPOKE_UDS` and
  `A2KAY_SPOKE_TOKEN` are present, the harness SHALL NOT open the stores
  (`build_components` is not called); `ctx` instead routes every read/write to the
  matching canonical verb over a2kit's internal spoke
  (`a2kit.spoke.client(sock, token)`), so writes funnel back through the one
  single-writer core and never lock-conflict with it. The job-facing API and
  return shapes are identical to DirectCtx. `ctx.llm` remains local to the
  subprocess (heavy compute does not loop back).

In both modes all reads/writes performed via `ctx` go through the same validation
and activity logging as interactive verbs. The runner SHALL enforce
`timeout_seconds` (killing the subprocess on overrun), apply the job's resource
limits to the subprocess, and capture the job's JSON result from stdout.

#### Scenario: a trusted job runs and its writes are validated

- **WHEN** a trusted job calls `ctx.create(...)` to create an entity
- **THEN** the entity is created through the normal validation path
- **AND** the run records an activity/audit entry

#### Scenario: a job receives arguments over stdin

- **GIVEN** a job whose `run` is declared as `run(ctx, args)`
- **WHEN** it is dispatched with `args={"path": "raw/x.pdf"}`
- **THEN** the harness passes `{"path": "raw/x.pdf"}` as the job's `args`
- **AND** the arguments were sent over the child's stdin, not the environment

#### Scenario: an argless job is unaffected by the args path

- **GIVEN** a job whose `run` is declared as `run(ctx)`
- **WHEN** it is dispatched (with or without args)
- **THEN** it is called `run(ctx)` exactly as before

#### Scenario: oversized or non-object args are refused before spawning

- **WHEN** `run_job` is called with args that are not a JSON object, or whose serialized size exceeds the cap
- **THEN** it fails with a typed error and no subprocess is spawned

#### Scenario: a loopback job writes while the core holds the store

- **WHEN** a job is spawned with `A2KAY_SPOKE_UDS` / `A2KAY_SPOKE_TOKEN` while a
  live serve holds the single-writer DuckDB
- **THEN** the harness builds `LoopbackCtx` without opening the stores
- **AND** `ctx.create(...)` / `ctx.read(...)` round-trip over the spoke and the
  write lands through the core with no lock conflict

#### Scenario: the standalone path is unchanged

- **WHEN** a job is run with no spoke env vars present
- **THEN** the harness builds `DirectCtx` in-process as before and the job behaves
  identically

#### Scenario: a job run by hand from the CLI runs with or without a server

- **WHEN** the owner runs `a2kay admin run_job --name <job>` on a trusted vault,
  with no server running or with one that owns the vault
- **THEN** the job runs looped back through the process that owns the vault
- **AND** its outcome is recorded, never an owner-lock conflict

#### Scenario: an over-time job is killed

- **WHEN** a job exceeds its `timeout_seconds`
- **THEN** the subprocess is terminated
- **AND** `job_status` reports the run as timed-out, not successful

#### Scenario: a job that errors reports failure with its message

- **WHEN** a job's `run(ctx)` raises
- **THEN** `run_job` returns a failed result carrying the error
- **AND** the failure does not corrupt the vault or graph

### Requirement: An in-serve spawner runs loopback jobs under a minted lease

a2kay SHALL provide an in-serve `JobSpawner` that runs a job as a loopback
subprocess: it mints a lease on the serve process's shared `LeaseRegistry`,
spawns `python -m a2kay.jobsdk <job>` passing the spoke socket path and the lease
token in the child environment (`A2KAY_SPOKE_UDS` / `A2KAY_SPOKE_TOKEN`), passes
optional job arguments to the child over stdin, enforces the job's
`timeout_seconds`, applies the job's resource limits to the subprocess, and
**revokes the lease on exit** (success, failure, or timeout). `JobSpawner.run`
SHALL accept an optional `args` value threaded identically to `run_job`. The
lease's scopes SHALL be least-privilege for jobs. The spawner is the mechanism a
scheduler and on-demand dispatch (e.g. attachment conversion) drive; this
requirement does not add an autonomous trigger.

#### Scenario: the lease is minted for the run and revoked after

- **WHEN** the spawner runs a job
- **THEN** a lease is minted before the subprocess starts and the job authenticates
  to the spoke with it
- **AND** the lease is revoked once the subprocess exits, so the token no longer
  resolves

#### Scenario: the spawner threads arguments to the job

- **WHEN** `JobSpawner.run(name, args={"path": "raw/x.pdf"})` is called
- **THEN** the job receives `{"path": "raw/x.pdf"}` over stdin as its `args`

#### Scenario: the lease is revoked even when the job fails or times out

- **WHEN** a spawned job raises or exceeds its timeout
- **THEN** the spawner still revokes the lease on exit (no leaked live token)

### Requirement: The job subprocess runs under resource limits

The system SHALL apply operating-system resource limits to every job subprocess,
in addition to the wall-clock `timeout_seconds`, via a `preexec_fn` that calls
`setrlimit` before `exec`: an address-space (memory) cap, a maximum file-size
cap, and a process-count cap. Sensible defaults SHALL be defined by a2kay and a
job MAY override them through a `resource_limits` block in its metadata. A job
that exceeds a limit SHALL fail cleanly — reported as a job failure like any
other — and SHALL NOT take down the serve process or corrupt the vault.

#### Scenario: limits are applied to the subprocess

- **WHEN** a job runs
- **THEN** its subprocess has the configured address-space, file-size, and process-count rlimits set

#### Scenario: a job exceeding the file-size limit fails cleanly

- **GIVEN** a job configured with a small file-size limit
- **WHEN** it attempts to write a file larger than the limit
- **THEN** the job fails and is reported as a failed run
- **AND** the serve process is unaffected

#### Scenario: a job may tune its own limits

- **GIVEN** a job declaring a `resource_limits` override in its metadata
- **WHEN** it is dispatched
- **THEN** the subprocess is spawned with the job's overridden limits rather than the defaults

### Requirement: A job declares the kinds it needs

A job's `__a2kay_job__` MAY list `kinds`. A job whose listed kinds are not all registered
SHALL NOT be scheduled or dispatched by a trigger, `run_job` SHALL refuse it with reason
`job_kinds_missing`, `admin.list_jobs` SHALL show the missing kinds, and `validate_vault`
SHALL report it as `job_kinds_missing` at `info` severity.

#### Scenario: A job whose kind is missing is skipped and reported

- **GIVEN** a trusted job declaring `kinds: ["note"]` on a vault with no `note` kind
- **WHEN** the scheduler ticks and the vault is validated
- **THEN** the job does not run, and `validate_vault` reports `job_kinds_missing` naming `note`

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

### Requirement: A job run writes no bytecode into the vault

The job subprocess SHALL run with Python's bytecode cache off (`PYTHONDONTWRITEBYTECODE=1`), for
a scheduled run, a triggered run and a run by hand alike, so a job run creates no file in the
vault but what the job writes through its ctx. Boot recovery treats `.a2kay/` as the owner's
config, so a bytecode file there would otherwise be committed at the next start.

#### Scenario: A scheduled run leaves no bytecode, and a restart commits none

- **GIVEN** a trusted vault with one job, served with its job runtime and its history in git
- **WHEN** the scheduler runs the job
- **THEN** the vault holds no `.a2kay/jobs/__pycache__/`
- **AND** after the server stops and starts again, no `.pyc` file is in the vault's history

#### Scenario: A run by hand leaves no bytecode

- **GIVEN** a trusted vault with one job and no server
- **WHEN** the owner runs `a2kay admin run_job --name <job>`
- **THEN** the vault holds no `.a2kay/jobs/__pycache__/`
