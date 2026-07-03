## ADDED Requirements

### Requirement: entity resource reads emit a read-side activity record

Each entity resource read — the `kay://entity` index, the `kay://entity/{kind}` browse listing, and the `kay://entity/{kind}/{id}` content read — SHALL emit exactly one read-side activity record per call when an audit emitter is configured, reusing the same auditing mechanism as entity verbs (the same redaction, latency measurement, and result labeling). Resource reads SHALL be recorded under verb names distinct from the entity verbs so the activity log distinguishes a resource read from a verb call. A read that fails (unknown kind or missing id) SHALL be recorded with its error result label, not dropped. When no audit emitter is configured, recording SHALL be a no-op (identical to a verb invoked without an emitter), and the read SHALL still succeed.

#### Scenario: a successful resource read is recorded once

- **GIVEN** an audit emitter is configured and an existing entity
- **WHEN** its `kay://entity/{kind}/{id}` resource is read
- **THEN** exactly one activity record is appended for that read with a success result
- **AND** it is recorded under a resource verb name distinct from `entity.read`

#### Scenario: a failed resource read is recorded with its error

- **GIVEN** an audit emitter is configured
- **WHEN** a `kay://entity/{kind}/{id}` read is attempted for a missing id
- **THEN** one activity record is appended carrying an error result label

#### Scenario: index and browse reads are recorded

- **GIVEN** an audit emitter is configured
- **WHEN** the `kay://entity` index and a `kay://entity/{kind}` browse resource are read
- **THEN** each appends one activity record under its own resource verb name

#### Scenario: without an emitter the read still works and records nothing

- **GIVEN** no audit emitter is configured
- **WHEN** an entity resource is read
- **THEN** the read returns its content and no activity record is appended
