## ADDED Requirements

### Requirement: a kay://entity/{kind} resource lists the entities within a kind

The system SHALL expose a templated MCP resource `kay://entity/{kind}` returning a compact markdown listing of the entities of that kind, one row per entity carrying its `id`, its `title` (when set), and its `kay://entity/{kind}/{id}` address. The listing SHALL be sourced from the graph index (no per-entity file reads) and SHALL be ordered deterministically by `id`. A read for a kind absent from the ontology SHALL raise a typed not-found error surfaced as a resource read failure; a registered kind with no entities SHALL return an empty listing (header only), not an error. The resource SHALL be MCP-only, read-only, and additive — it SHALL NOT alter or shadow the existing `kay://entity` index or `kay://entity/{kind}/{id}` content resources.

#### Scenario: listing a kind enumerates its entities with addresses

- **GIVEN** a kind with several stored entities
- **WHEN** an MCP client reads `kay://entity/{kind}` for that kind
- **THEN** it receives a markdown listing with one row per entity, each carrying the entity's id, its title when set, and its `kay://entity/{kind}/{id}` address

#### Scenario: an empty kind lists nothing without erroring

- **GIVEN** a kind registered in the ontology with no stored entities
- **WHEN** its `kay://entity/{kind}` resource is read
- **THEN** it returns an empty listing (header only) and does not raise

#### Scenario: an unknown kind is a clean resource error

- **GIVEN** a kind that is not defined in the ontology
- **WHEN** a `kay://entity/{kind}` resource read is attempted for it
- **THEN** the read fails with a typed not-found error rather than returning content

#### Scenario: the three resource tiers compose

- **WHEN** the App is built
- **THEN** `kay://entity`, `kay://entity/{kind}`, and `kay://entity/{kind}/{id}` are all registered on the MCP surface
- **AND** the browse tier does not shadow or alter the index or content resources
