## ADDED Requirements

### Requirement: entities are readable MCP resources addressed by their kay:// URI

The system SHALL expose a templated MCP resource `kay://entity/{kind}/{id}` whose read returns the addressed entity's canonical on-disk markdown (frontmatter and body) with media type `text/markdown`. The URI SHALL be the same `kay://entity/{kind}/{id}` scheme the graph already mints for entity nodes, and the returned content SHALL be byte-for-byte the entity file's content (the same content `entity.read` resolves and that git syncs), resolved through the shared entity reader so the resource and the verb cannot diverge. The resource SHALL be exposed on the MCP surface only.

#### Scenario: reading an entity resource returns its markdown

- **GIVEN** an entity stored at its canonical path with frontmatter and a body
- **WHEN** an MCP client reads `kay://entity/{kind}/{id}` for that entity
- **THEN** it receives the entity's markdown (frontmatter and body) as `text/markdown`

#### Scenario: resource content matches the entity verb

- **GIVEN** an existing entity
- **WHEN** its `kay://entity/{kind}/{id}` resource is read and `entity.read` is called for the same kind and id
- **THEN** both resolve the same underlying file content

### Requirement: an unknown entity resource read fails cleanly

A read of `kay://entity/{kind}/{id}` for a kind absent from the ontology, or for an id with no stored file, SHALL raise a typed error that the MCP layer surfaces as a resource read failure. The handler SHALL NOT return empty or fabricated content and SHALL NOT crash the server.

#### Scenario: missing id is a clean resource error

- **GIVEN** a kind that exists in the ontology but an id with no stored entity
- **WHEN** the `kay://entity/{kind}/{id}` resource is read
- **THEN** the read fails with a typed not-found error and the server keeps serving

#### Scenario: unknown kind is a clean resource error

- **GIVEN** a kind that is not defined in the ontology
- **WHEN** a `kay://entity/{kind}/{id}` resource read is attempted for it
- **THEN** the read fails with a typed error rather than returning content

### Requirement: a kay://entity index resource lists addressable kinds

The system SHALL expose a static MCP resource `kay://entity` returning a compact markdown listing of the addressable entity kinds, each with its count and the `kay://entity/{kind}/{id}` address shape, so a client can discover what is attachable without enumerating individual documents. The index SHALL list kinds, not per-document URIs.

#### Scenario: the index advertises kinds and how to address them

- **WHEN** an MCP client reads `kay://entity`
- **THEN** it receives a markdown listing of entity kinds with counts and the `kay://entity/{kind}/{id}` address shape
- **AND** the listing does not enumerate every individual entity

### Requirement: entity resources are registered on the MCP surface and additive

The resource registrations SHALL be installed on the App's MCP surface at composition time and SHALL be additive: they SHALL NOT alter, remove, or shadow any existing tool, and they SHALL NOT be exposed on the CLI or HTTP surfaces. Resources SHALL be read-only and introduce no new write path.

#### Scenario: resources are present on MCP without disturbing tools

- **WHEN** the App is built
- **THEN** the `kay://entity/{kind}/{id}` and `kay://entity` resources are registered on the MCP surface
- **AND** the existing tool set is unchanged
- **AND** no resource is reachable from the CLI or HTTP surfaces
