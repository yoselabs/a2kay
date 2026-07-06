## ADDED Requirements

### Requirement: The node index carries projection_status as a queryable queue

The system SHALL add a `projection_status` column to the graph `node` table, derived by the indexer from the entity's frontmatter `projection_status` field (absent → null). The column SHALL be added by a guarded, in-place schema migration (a `SCHEMA_VERSION` bump), so an existing index upgrades without a full rebuild. `projection_status` SHALL be an allowed `graph.query` filter field, so `graph.query(where={projection_status: "pending"})` enumerates the projection queue. The graph remains rebuildable — the column re-derives from files on a full reindex.

#### Scenario: projection_status is indexed and queryable

- **GIVEN** an entity whose frontmatter has `projection_status: pending`
- **WHEN** the vault is indexed and `graph.query(where={projection_status: "pending"})` runs
- **THEN** the entity's node is returned

#### Scenario: an existing index migrates in place

- **GIVEN** a graph index created before this change (no projection_status column)
- **WHEN** the store opens at the new schema version
- **THEN** the `projection_status` column is added in place (existing rows null) without a full rebuild
