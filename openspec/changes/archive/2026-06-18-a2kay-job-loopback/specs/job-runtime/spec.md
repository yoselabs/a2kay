## MODIFIED Requirements

### Requirement: The runner executes a trusted job as a subprocess with an in-process ctx

`run_job` SHALL execute a trusted job by spawning a subprocess under a2kay's own
interpreter (`sys.executable -m a2kay.jobsdk <job>`), so a2kay is importable
without a separate dependency-resolution step. Inside the subprocess an
in-process harness invokes the job's `run(ctx)` with a `ctx` exposing the
validated read/write surface and, when `needs` includes `llm`, `ctx.llm`.

The `ctx` SHALL be **dual-mode**, selected by the subprocess environment:

- **DirectCtx (default, standalone).** With no spoke coordinates in the
  environment, the harness builds the a2kay app in-process (`build_components`)
  and `ctx` drives the routers directly. This is the standalone `admin run_job`
  path (no live server) and is unchanged.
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
`timeout_seconds` (killing the subprocess on overrun) and capture the job's JSON
result from stdout.

#### Scenario: a trusted job runs and its writes are validated

- **WHEN** a trusted job calls `ctx.create(...)` to create an entity
- **THEN** the entity is created through the normal validation path
- **AND** the run records an activity/audit entry

#### Scenario: a loopback job writes while the core holds the store

- **WHEN** a job is spawned with `A2KAY_SPOKE_UDS` / `A2KAY_SPOKE_TOKEN` while a
  live serve holds the single-writer DuckDB
- **THEN** the harness builds `LoopbackCtx` without opening the stores
- **AND** `ctx.create(...)` / `ctx.read(...)` round-trip over the spoke and the
  write lands through the core with no lock conflict

#### Scenario: the standalone path is unchanged

- **WHEN** a job is run with no spoke env vars present (standalone `admin run_job`)
- **THEN** the harness builds `DirectCtx` in-process as before and the job behaves
  identically

#### Scenario: an over-time job is killed

- **WHEN** a job exceeds its `timeout_seconds`
- **THEN** the subprocess is terminated
- **AND** `job_status` reports the run as timed-out, not successful

#### Scenario: a job that errors reports failure with its message

- **WHEN** a job's `run(ctx)` raises
- **THEN** `run_job` returns a failed result carrying the error
- **AND** the failure does not corrupt the vault or graph

## ADDED Requirements

### Requirement: An in-serve spawner runs loopback jobs under a minted lease

a2kay SHALL provide an in-serve `JobSpawner` that runs a job as a loopback
subprocess: it mints a lease on the serve process's shared `LeaseRegistry`,
spawns `python -m a2kay.jobsdk <job>` passing the spoke socket path and the lease
token in the child environment (`A2KAY_SPOKE_UDS` / `A2KAY_SPOKE_TOKEN`), enforces
the job's `timeout_seconds`, and **revokes the lease on exit** (success, failure,
or timeout). The lease's scopes SHALL be least-privilege for jobs. The spawner is
the mechanism a future scheduler drives; this requirement does not add an
autonomous trigger.

#### Scenario: the lease is minted for the run and revoked after

- **WHEN** the spawner runs a job
- **THEN** a lease is minted before the subprocess starts and the job authenticates
  to the spoke with it
- **AND** the lease is revoked once the subprocess exits, so the token no longer
  resolves

#### Scenario: the lease is revoked even when the job fails or times out

- **WHEN** a spawned job raises or exceeds its timeout
- **THEN** the spawner still revokes the lease on exit (no leaked live token)
