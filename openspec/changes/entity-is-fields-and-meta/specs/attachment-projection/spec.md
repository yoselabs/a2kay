## ADDED Requirements

### Requirement: Projection state is part of the entity's meta

An entity of a projecting kind SHALL carry its projection state in its meta, never in its fields: the status (`pending | done | failed`) and, when recorded, the engine, the fidelity, the lost and warning lists, and a failure reason. The file storage SHALL keep writing it to the file as `projection_status` plus a `projection` block, so the file stays readable as before and the graph's `projection_status` column is unchanged.

Projection state SHALL be written by its own store operation, not by a field write. The mark-pending on a new source attachment and the projection job's `done`/`failed` SHALL both go through it. While the wire carries frontmatter, `entity.update` SHALL route `projection_status` and `projection` keys to that operation, in the same write as any body or field change in the call.

`entity.read` SHALL report the state as `meta["projection"]` with at least the status, plus engine and fidelity when recorded. An entity with no projection state SHALL have no `projection` key in `meta`.

#### Scenario: Reading a projecting entity reports projection status in meta

- **GIVEN** an `artifact` entity with `projection_status: done` in its file
- **WHEN** `entity.read(type="artifact", id=...)` is called
- **THEN** `meta["projection"]` reports status `done`
- **AND** `projection_status` is not among the entity's fields in the store

#### Scenario: The projection job's update lands as projection state

- **GIVEN** an `artifact` entity marked pending
- **WHEN** the projection job calls `entity.update` with a new body and frontmatter `{"projection_status": "done", "projection": {"engine": "markitdown", "fidelity": "high"}}`
- **THEN** the body and the projection state are written in one write
- **AND** a later read reports `meta["projection"]` with status `done`, engine `markitdown` and fidelity `high`

#### Scenario: A non-projecting entity carries no projection meta

- **WHEN** an entity without projection state is read
- **THEN** `meta` has no `projection` key

## REMOVED Requirements

### Requirement: Projection status is surfaced on read via an enricher

**Reason**: The read-enricher pipeline is removed; projection state is built once by the entity store's read, as part of the entity's typed meta.

**Migration**: See "Projection state is part of the entity's meta". The `meta["projection"]` shape on read is unchanged.
