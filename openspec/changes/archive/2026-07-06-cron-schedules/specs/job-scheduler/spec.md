## MODIFIED Requirements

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
