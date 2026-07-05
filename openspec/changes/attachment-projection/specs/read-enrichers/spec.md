## ADDED Requirements

### Requirement: the projection-status enricher surfaces projection state on read

The system SHALL register a projection-status enricher as the second enricher on the read-enricher pipeline, keyed on the `projection_status` frontmatter field. When present, it SHALL contribute `meta["projection"]` carrying at least the status (`pending | done | failed`) and, when recorded, the engine and fidelity. It is first-party and read-only like every enricher, and runs only for entities that carry projection status (field-keyed).

#### Scenario: a projecting entity reports projection status in meta

- **GIVEN** an entity with `projection_status: done`
- **WHEN** `entity.read` is called for it
- **THEN** `meta["projection"]` reports status `done`

#### Scenario: a non-projecting entity carries no projection meta

- **WHEN** an entity without `projection_status` is read
- **THEN** `meta` has no `projection` key
