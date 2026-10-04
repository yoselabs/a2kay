# read-enrichers Specification

## Purpose
Read responses carry a stable meta envelope that first-party, read-only, field-keyed enrichers write into, so a caller learns about an entity's attachments or projection state in the same response rather than through a second round trip. Enrichers are additive and cannot change the entity itself; the envelope shape is stable so a client can ignore enrichers it does not know.

## Requirements

### Requirement: read responses carry a stable meta envelope

The system SHALL include a `meta` envelope (an object) on the `entity.read` response. The envelope SHALL be additive and stable: absent contributions leave it empty (`{}`), and a client that ignores it is unaffected. The envelope SHALL be built from the entity's typed meta, which the entity store produces when it reads the entity; there SHALL be one producer of these facts, and the read verb SHALL only map the typed meta onto the envelope. It SHALL NOT re-read the entity or derive them a second time.

Until the wire changes, the envelope SHALL carry exactly these keys: `attachments` (`{count, has_raw, names}`) when the entity has at least one attachment, `projection` (`{status, engine?, fidelity?}`) when the entity has projection state, `defaulted` (the names of the fields the read filled from the kind's defaults) when there is at least one, and `truncated: true` when `body` is not the whole body.

#### Scenario: read includes an (possibly empty) meta envelope

- **WHEN** `entity.read(type, id)` returns
- **THEN** the response has a `meta` object field
- **AND** an entity with no attachments and no projection state yields `meta == {}`

#### Scenario: reading an entity with attachments reports them in meta

- **GIVEN** entity `(type="call", id="c1")` with two attachments
- **WHEN** `entity.read(type="call", id="c1")` is called
- **THEN** `meta["attachments"]` reports a count of 2, that raw attachments are present, and both names

#### Scenario: the store and the envelope agree

- **GIVEN** an entity the store reads with two attachments and projection status `done`
- **WHEN** `entity.read` is called for it
- **THEN** `meta["attachments"]["names"]` equals the names in the entity's typed meta, and `meta["projection"]["status"]` is `done`

#### Scenario: read marks defaults and a budgeted body in meta

- **GIVEN** a project that leaves out its defaulted `status` and has a body over the read budget
- **WHEN** it is read
- **THEN** `meta["defaulted"]` lists `status` and `meta["truncated"]` is true
