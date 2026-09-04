# read-enrichers Specification

## Purpose
Read responses carry a stable meta envelope that first-party, read-only, field-keyed enrichers write into, so a caller learns about an entity's attachments or projection state in the same response rather than through a second round trip. Enrichers are additive and cannot change the entity itself; the envelope shape is stable so a client can ignore enrichers it does not know.

## Requirements
### Requirement: read responses carry a stable meta envelope

The system SHALL include a `meta` envelope (an object) on the `entity.read` response. The envelope SHALL be additive and stable: absent contributions leave it empty (`{}`), and a client that ignores it is unaffected. The envelope SHALL be populated only by the read-enricher pipeline; the read verb itself SHALL NOT compute domain fields into `meta` directly.

#### Scenario: read includes an (possibly empty) meta envelope

- **WHEN** `entity.read(type, id)` returns
- **THEN** the response has a `meta` object field
- **AND** an entity with no enricher-relevant fields yields `meta == {}`

### Requirement: enrichers are first-party, read-only, and field-keyed

The read-enricher pipeline SHALL run only enrichers registered in package code at application build; it SHALL NOT load any enricher supplied by the vault or by user data. Each enricher SHALL declare the frontmatter field name(s) it consumes, and the pipeline SHALL invoke an enricher only when at least one declared field is present on the entity being read. An enricher SHALL be read-only: it is given already-read views (the entity document and graph reads) and SHALL NOT perform writes or side effects; the pipeline SHALL NOT hand any writer to an enricher.

#### Scenario: an enricher runs only when its declared field is present

- **GIVEN** an enricher declaring the field `attachments`
- **WHEN** an entity without an `attachments` field is read
- **THEN** that enricher does not run and contributes nothing to `meta`
- **AND** when an entity with an `attachments` field is read, the enricher runs and its output appears under `meta`

#### Scenario: no vault-supplied enricher is ever loaded

- **WHEN** the enricher pipeline is assembled
- **THEN** it draws only from the package-registered enricher set, never from vault files

### Requirement: the attachments enricher surfaces attachment presence on read

The system SHALL ship an `attachments` enricher, keyed on the `attachments` frontmatter field, that contributes `meta["attachments"]` describing the entity's raw attachments (at least a count and whether any raw attachment is present). This is the first registration on the pipeline; the projection-status enricher is added by a later change on the same protocol.

#### Scenario: reading an entity with attachments reports them in meta

- **GIVEN** entity `(type="call", id="c1")` with two attachments
- **WHEN** `entity.read(type="call", id="c1")` is called
- **THEN** `meta["attachments"]` reports a count of 2 and that raw attachments are present

### Requirement: the projection-status enricher surfaces projection state on read

The system SHALL register a projection-status enricher as the second enricher on the read-enricher pipeline, keyed on the `projection_status` frontmatter field. When present, it SHALL contribute `meta["projection"]` carrying at least the status (`pending | done | failed`) and, when recorded, the engine and fidelity. It is first-party and read-only like every enricher, and runs only for entities that carry projection status (field-keyed).

#### Scenario: a projecting entity reports projection status in meta

- **GIVEN** an entity with `projection_status: done`
- **WHEN** `entity.read` is called for it
- **THEN** `meta["projection"]` reports status `done`

#### Scenario: a non-projecting entity carries no projection meta

- **WHEN** an entity without `projection_status` is read
- **THEN** `meta` has no `projection` key

