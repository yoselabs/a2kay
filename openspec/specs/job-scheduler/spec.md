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
whose `schedule` is **due**, dispatch it via `JobSpawner.run(name, spoke_uds=...)`.
A `schedule` is either an **interval** (`"30s"`/`"6h"`/`"1d"`) — due when it has
elapsed since the last recorded run (never-run → due immediately) — or a 5-field
**cron** expression (`"0 3 * * *"`, `"*/15 * * * *"`) — due when a scheduled fire
has passed since the last run, where a never-run cron job's basis is the moment of
discovery, so it fires at its *next* scheduled time rather than backfiring past
occurrences. An unparseable `schedule` is never due (logged, not raised). Because
the spawner is blocking, the scheduler SHALL run each dispatch off the event loop
(in an executor) so the spoke stays responsive. A job that is still running SHALL
NOT be dispatched again; its due tick is skipped until the prior run completes. A
job with no `schedule` SHALL never be fired by the scheduler. The scheduler SHALL
refuse to fire jobs from an untrusted vault (the spawner's trust gate is unchanged).

#### Scenario: a due job is fired through the spawner

- **WHEN** a valid job's `schedule` (interval or cron) is due since its last run
- **THEN** the scheduler dispatches it via the loopback spawner off the event loop
- **AND** the run's outcome is recorded in durable run history

#### Scenario: a never-run cron job fires at its next scheduled time, not on discovery

- **GIVEN** a job with `schedule: "0 3 * * *"` that has never run, first seen at 14:00
- **WHEN** the scheduler ticks
- **THEN** the job is not fired for the 03:00 that already passed today
- **AND** it becomes due at the next 03:00

#### Scenario: a cron job is due once a scheduled fire has passed since its last run

- **GIVEN** a job with `schedule: "0 3 * * *"` whose last run was today at 03:00
- **WHEN** the scheduler ticks the next day at or after 03:00
- **THEN** the job is due and dispatched

#### Scenario: an already-running job is not double-fired

- **WHEN** a job's next due time comes while its previous run is still in flight
- **THEN** the scheduler skips that tick for the job and does not stack a second run

#### Scenario: a job without a schedule is never auto-fired

- **WHEN** a job declares no `schedule`
- **THEN** the scheduler never fires it (it remains runnable only via `admin run_job`)

### Requirement: the default served deployment runs the job runtime, gated by trust

The shipped serve deployment SHALL enable the internal spoke by default, so the
on-serve scheduler runs out of the box — both time-due jobs and event-triggered
(reactive) jobs fire without extra operator action. Job **execution** SHALL remain
gated by vault trust independently of the spoke: when the vault is not trusted, the
scheduler SHALL still run but every dispatched job SHALL be refused before spawning
(`resolve_trusted_record` → `TrustRequiredError`), so no job code executes and
serve stays up. The a2kay-registered on-serve service (the one the shipped `serve`
invokes) SHALL be what drives this — not a test-only stand-in.

#### Scenario: a reactive job fires through the real on-serve service over a trusted vault

- **GIVEN** a trusted vault with a job declaring `triggers: ["project.created"]`
- **AND** the real registered on-serve service is running with a serve context whose `internal_uds` is bound to the spoke
- **WHEN** `entity.create(type="project", …)` commits and publishes its `ChangeEvent`
- **THEN** the service's scheduler matches the trigger and fires the job through the loopback spoke
- **AND** the job's write lands in the single-writer core

#### Scenario: an untrusted vault runs the scheduler but executes nothing

- **GIVEN** an untrusted vault with the same job and a bound spoke
- **WHEN** a matching `ChangeEvent` is published
- **THEN** the scheduler dispatches the job but the spawn is refused with `TrustRequiredError` before any subprocess runs
- **AND** no job write occurs and the serve process stays up

### Requirement: Reactive runs coalesce per job

A triggered job SHALL receive `node_uris`, the changed entities, in its args; there is no other spelling. When an event
triggers a job that is already running, the scheduler SHALL add the entity to that job's pending
set instead of dropping it, and SHALL start one more run with the whole set once the running one
ends. At most one run per job SHALL be pending, and its set SHALL be capped; past the cap, entities
are left to the job's scheduled run.

#### Scenario: A bulk import does not spawn a process per write

- **GIVEN** a job triggered by `artifact.created`
- **WHEN** 200 artifacts are created while it runs
- **THEN** the job runs once more, with the 200 uris in `node_uris`
