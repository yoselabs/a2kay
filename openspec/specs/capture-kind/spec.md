# capture-kind Specification

## Purpose
The `capture` kind: anything that arrived unclassified — a dropped file, a dictated idea, an inbox note — held in one triage queue until it is absorbed into a real entity, parked or dropped.

## Requirements

### Requirement: A capture must leave the queue

The kernel pack SHALL ship a root `capture` kind placed under `Inbox/`, with fields `title` (required), `status` (enum `new | parked | triaged | absorbed | dropped`, default `new`), `subtype` (string: idea, observation, note, report, task, file …), `source` (string: text, voice, agent, drop …), `absorbed_into` (`link[any]`), `about` (`list[link[any]]`), and for a dropped file `sha256`, `origin_path` and `arrived_at`. A capture whose `status` is `absorbed` SHALL carry `absorbed_into`.

#### Scenario: A dictated idea
- **WHEN** an agent records "try a dedupe job for sources" as a capture with `subtype: idea`
- **THEN** it is placed under `Inbox/` with `status: new`

#### Scenario: Absorbed without a target
- **WHEN** a capture is updated to `status: absorbed` with no `absorbed_into`
- **THEN** the write is refused with reason `required_field` naming `absorbed_into`

#### Scenario: Parked is GTD someday
- **WHEN** a K Inbox note with status `incubated` is migrated
- **THEN** it becomes a capture with `status: parked`
