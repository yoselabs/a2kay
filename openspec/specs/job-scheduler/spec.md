# job-scheduler Specification

## Purpose
a2kay fires time-due jobs from inside a live `serve` process: an on-serve scheduler service (a2kit ADR-0030 `serve_services`) polls the vault's jobs on a fixed tick and dispatches each whose `schedule` interval has elapsed through the loopback `JobSpawner`, off the event loop, so every scheduled run funnels back through the one single-writer core over the internal spoke. Run outcomes are persisted to durable run history. The scheduler is serve-only and inert without an internal spoke, so CLI verbs and a plain `serve` fire nothing.

## Requirements

### Requirement: serve runs a scheduler only when an internal spoke is present

a2kay SHALL register an on-serve scheduler service that a2kit's `serve` runs as a
background task inside the serve runtime lifecycle. The scheduler SHALL run **only**
under `serve` (never for a plain CLI verb invocation) and **only** when `serve` was
started with `--internal-uds` (an internal spoke is present). When no internal spoke
is bound, the scheduler SHALL do nothing and `serve` SHALL behave exactly as it does
without a scheduler.

The scheduler SHALL obtain its spoke socket path from the serve context (the bound
`internal_uds`) and drive jobs through the loopback `JobSpawner`, so every scheduled
run funnels back through the one single-writer core.

#### Scenario: a CLI verb never starts the scheduler

- **WHEN** a2kay is invoked as a one-shot CLI verb (e.g. `entity read`)
- **THEN** no scheduler is started and no job is fired

#### Scenario: serve without an internal spoke starts no scheduler

- **WHEN** `serve` is started without `--internal-uds`
- **THEN** the scheduler service is present but inert, and serve behaves as today

#### Scenario: serve with an internal spoke runs the scheduler

- **WHEN** `serve --internal-uds PATH` is started over a trusted vault
- **THEN** the scheduler runs for the lifetime of serve, sharing its runtime and lease registry
- **AND** it drives due jobs through the spoke at `PATH`

### Requirement: the scheduler fires time-due jobs off the event loop without overlap

The scheduler SHALL poll the vault's jobs on a fixed tick and, for each valid job
whose `schedule` interval has elapsed since its last recorded run, dispatch it via
`JobSpawner.run(name, spoke_uds=...)`. Because the spawner is blocking, the
scheduler SHALL run each dispatch off the event loop (in an executor) so the spoke
stays responsive. A job that is still running SHALL NOT be dispatched again; its due
tick is skipped until the prior run completes. A job with no `schedule` SHALL never
be fired by the scheduler. The scheduler SHALL refuse to fire jobs from an untrusted
vault (the spawner's trust gate is unchanged).

#### Scenario: a due job is fired through the spawner

- **WHEN** a valid job's `schedule` interval has elapsed since its last run
- **THEN** the scheduler dispatches it via the loopback spawner off the event loop
- **AND** the run's outcome is recorded in durable run history

#### Scenario: an already-running job is not double-fired

- **WHEN** a job's next interval comes due while its previous run is still in flight
- **THEN** the scheduler skips that tick for the job and does not stack a second run

#### Scenario: a job without a schedule is never auto-fired

- **WHEN** a job declares no `schedule`
- **THEN** the scheduler never fires it (it remains runnable only via `admin run_job`)

#### Scenario: an untrusted vault fires nothing

- **WHEN** the served vault is not trusted for jobs
- **THEN** serve runs normally but the scheduler fires no jobs
