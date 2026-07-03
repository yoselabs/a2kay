# change-events Specification

## Purpose
a2kay reacts to its own vault changes. Every committed entity write publishes a `ChangeEvent` to an in-process bus; under `serve` (and only there, with an internal spoke bound) a dispatcher matches each event against jobs' declared `triggers` and fires matches through the loopback `JobSpawner` — off the event loop, recorded to durable run history, and overlap-suppressed sharing one in-flight set with the time-trigger scheduler. This is the event-trigger counterpart to the scheduler's time triggers; the filesystem watcher (`a2kay-daemon`) will be a second event source for this same bus.

## Requirements

### Requirement: an in-process change bus carries committed-write events

a2kay SHALL provide an in-process `ChangeEventBus` that the entity write path
publishes to after each committed write. Subscribers SHALL be able to attach and
detach; `publish` SHALL invoke each current subscriber synchronously and SHALL be
a no-op when there are no subscribers. The bus SHALL NOT persist events and SHALL
hold no state beyond its current subscriber set (a fresh process starts empty).

#### Scenario: a published event reaches every subscriber

- **WHEN** two subscribers are attached and an event is published
- **THEN** both subscribers are invoked with that event

#### Scenario: a detached subscriber stops receiving events

- **WHEN** a subscriber detaches and an event is then published
- **THEN** it is not invoked

### Requirement: serve runs an event dispatcher only when an internal spoke is present

a2kay SHALL subscribe an event dispatcher to the change bus **only** under `serve`
(never for a plain CLI verb) and **only** when `serve` was started with
`--internal-uds` (an internal spoke is present). When no internal spoke is bound,
no dispatcher is attached and writes publish to a bus with no job-firing
subscriber. The dispatcher SHALL share the serve process's single run-history
handle, lease registry, and in-flight set with the time-trigger scheduler, so a
job that declares **both** a `schedule` and a `trigger` is never fired twice
concurrently.

#### Scenario: a CLI verb attaches no dispatcher

- **WHEN** a2kay is invoked as a one-shot CLI verb that writes an entity
- **THEN** no job is fired by the write

#### Scenario: serve without an internal spoke fires no triggered jobs

- **WHEN** `serve` is started without `--internal-uds` and an entity is written
- **THEN** the write commits and publishes, but no job is dispatched

#### Scenario: serve with an internal spoke dispatches triggered jobs

- **WHEN** `serve --internal-uds PATH` is started over a trusted vault and a write commits
- **THEN** the dispatcher matches the event against jobs' triggers and fires matches through the loopback spoke

### Requirement: the dispatcher fires trigger-matching jobs off the loop, recorded and overlap-suppressed

For each published `ChangeEvent`, the dispatcher SHALL fire every valid job whose
declared `triggers` match the event, via `JobSpawner.run(name, spoke_uds=...)` run
**off the event loop** (in an executor) so the write path and spoke stay
responsive. Each fired run's outcome SHALL be recorded to the durable run-history
store. A job already in flight SHALL NOT be fired again for a concurrent event
(the trigger is coalesced/dropped, not queued). A job with no matching trigger
SHALL NOT be fired. The dispatcher SHALL refuse to fire jobs from an untrusted
vault (the spawner's trust gate is unchanged).

#### Scenario: a matching event fires the job through the spawner

- **WHEN** a write publishes an event that matches a valid job's trigger
- **THEN** the job is dispatched via the loopback spawner off the event loop
- **AND** its outcome is recorded in durable run history

#### Scenario: a non-matching event fires nothing

- **WHEN** a write publishes an event that matches no job's triggers
- **THEN** no job is dispatched

#### Scenario: an already-running job is not double-fired by a new event

- **WHEN** an event matches a job that is still running from an earlier trigger or schedule
- **THEN** the dispatcher coalesces the event and does not stack a second run

#### Scenario: an untrusted vault fires nothing

- **WHEN** the served vault is not trusted for jobs
- **THEN** writes publish events but the dispatcher fires no jobs

### Requirement: trigger strings match by kind and op with wildcards

A job's `triggers` SHALL be matched against a `ChangeEvent` by a `kind.op` grammar:
two dot-separated segments, each either a literal or `*` (a bare `*` is sugar for
`*.*`). A trigger matches when its kind segment equals the event's `kind` or is
`*`, and its op segment equals the event's `op` or is `*`. A trigger that is not
two segments SHALL never match (and is surfaced as unsupported); the job remains
runnable by schedule or `admin run_job`.

#### Scenario: an exact kind.op trigger matches

- **WHEN** a job declares `triggers: ["project.created"]` and a project is created
- **THEN** the job is fired

#### Scenario: a wildcard op matches any op on a kind

- **WHEN** a job declares `triggers: ["project.*"]` and a project is updated or moved
- **THEN** the job is fired

#### Scenario: a wildcard kind matches any kind for an op

- **WHEN** a job declares `triggers: ["*.created"]` and any entity kind is created
- **THEN** the job is fired

#### Scenario: a non-matching trigger does not fire

- **WHEN** a job declares `triggers: ["task.created"]` and a project is created
- **THEN** the job is not fired
