## ADDED Requirements

### Requirement: Reactive runs coalesce per entity

The scheduler SHALL run a triggered job at most once per entity for a burst of events on that
entity, and SHALL bound how many reactive runs of one job are queued.

#### Scenario: A bulk import does not spawn a process per write

- **GIVEN** a job triggered by `artifact.created`
- **WHEN** 200 artifacts are created within a few seconds
- **THEN** the job is not started 200 times at once, and every artifact is handled
