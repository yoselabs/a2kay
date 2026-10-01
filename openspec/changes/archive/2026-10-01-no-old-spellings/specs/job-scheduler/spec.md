## MODIFIED Requirements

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
