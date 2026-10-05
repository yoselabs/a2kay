# mcp-resources Specification

## Purpose
Expose a2kay entities as readable MCP resources so MCP clients (claude.ai) can attach entity content to context directly: a templated `kay://entity/{type}/{id}` resource returning an entity's canonical on-disk markdown, plus a static `kay://entity` index listing addressable types. Resources are MCP-only, read-only, and additive; content resolves through the shared entity reader so the resource and `entity.read` cannot diverge.

## Requirements

### Requirement: entities are readable MCP resources addressed by their kay:// URI

The system SHALL expose a templated MCP resource `kay://entity/{type}/{id}` whose read returns
the addressed entity rendered as markdown with media type `text/markdown`. The rendering SHALL
be built from the same entity model `read` returns — never from the file on disk: a `# <title>`
heading, the entity's `ref`, its `fields` (a link field rendered as its `type/id` ref and title,
a waiting link as its text), and its `body`. Storage-only keys (`attachments`,
`projection_status`, timestamps, `version`) SHALL NOT appear as fields; the rendering MAY list
attachments by name. The URI SHALL be the `kay://entity/{type}/{id}` scheme the graph mints
for entity nodes; it is the only place the MCP surface shows a `kay://` URI, because a resource
needs a URI. The resource SHALL be exposed on the MCP surface only.

#### Scenario: reading an entity resource returns its markdown

- **GIVEN** a project `85` titled "Acme Rollout" with field `owner` linking to person `12` "Robin Vale" and a body
- **WHEN** an MCP client reads `kay://entity/project/85`
- **THEN** it receives `text/markdown` headed `# Acme Rollout`, showing `owner` as `person/12` "Robin Vale", followed by the body

#### Scenario: resource content matches the entity verb

- **GIVEN** an existing entity
- **WHEN** its resource is read and `read` is called for the same ref
- **THEN** the title, fields and body in the rendering equal those in the `read` result

#### Scenario: the rendering carries no storage keys

- **GIVEN** an entity whose file carries `attachments` and `projection_status` in frontmatter
- **WHEN** its resource is read
- **THEN** neither key appears as a field and no YAML frontmatter block is present

### Requirement: an unknown entity resource read fails cleanly

A read of `kay://entity/{type}/{id}` for a type absent from the ontology, or for an id with no stored file, SHALL raise a typed error that the MCP layer surfaces as a resource read failure. The handler SHALL NOT return empty or fabricated content and SHALL NOT crash the server.

#### Scenario: missing id is a clean resource error

- **GIVEN** a type that exists in the ontology but an id with no stored entity
- **WHEN** the `kay://entity/{type}/{id}` resource is read
- **THEN** the read fails with a typed not-found error and the server keeps serving

#### Scenario: unknown type is a clean resource error

- **GIVEN** a type that is not defined in the ontology
- **WHEN** a `kay://entity/{type}/{id}` resource read is attempted for it
- **THEN** the read fails with a typed error rather than returning content

### Requirement: a kay://entity index resource lists addressable types

The system SHALL expose a static MCP resource `kay://entity` returning a compact markdown listing of the addressable entity types, each with its count and the `kay://entity/{type}/{id}` address shape, so a client can discover what is attachable without enumerating individual documents. The index SHALL list types, not per-document URIs.

#### Scenario: the index advertises types and how to address them

- **WHEN** an MCP client reads `kay://entity`
- **THEN** it receives a markdown listing of entity types with counts and the `kay://entity/{type}/{id}` address shape
- **AND** the listing does not enumerate every individual entity

### Requirement: entity resources are registered on the MCP surface and additive

The resource registrations SHALL be installed on the App's MCP surface at composition time and SHALL be additive: they SHALL NOT alter, remove, or shadow any existing tool, and they SHALL NOT be exposed on the CLI or HTTP surfaces. Resources SHALL be read-only and introduce no new write path.

#### Scenario: resources are present on MCP without disturbing tools

- **WHEN** the App is built
- **THEN** the `kay://entity/{type}/{id}` and `kay://entity` resources are registered on the MCP surface
- **AND** the existing tool set is unchanged
- **AND** no resource is reachable from the CLI or HTTP surfaces

### Requirement: a kay://entity/{type} resource lists the entities within a type

The system SHALL expose a templated MCP resource `kay://entity/{type}` returning a compact
markdown listing of the entities of that type, one row per entity carrying its `ref`
(`type/id`) and its `title` (when set). The listing SHALL be sourced from the graph index (no
per-entity file reads) and SHALL be ordered deterministically by `id`. A read for a type absent
from the ontology SHALL raise a typed not-found error surfaced as a resource read failure; a
registered type with no entities SHALL return an empty listing (header only), not an error. The
resource SHALL be MCP-only, read-only, and additive — it SHALL NOT alter or shadow the existing
`kay://entity` index or `kay://entity/{type}/{id}` content resources.

#### Scenario: listing a type enumerates its entities with addresses

- **GIVEN** a type with several stored entities
- **WHEN** an MCP client reads `kay://entity/{type}` for that type
- **THEN** it receives a markdown listing with one row per entity, each carrying the entity's `type/id` ref and its title when set
- **AND** no row carries a path

#### Scenario: an empty type lists nothing without erroring

- **GIVEN** a type registered in the ontology with no stored entities
- **WHEN** its `kay://entity/{type}` resource is read
- **THEN** it returns an empty listing (header only) and does not raise

#### Scenario: an unknown type is a clean resource error

- **GIVEN** a type that is not defined in the ontology
- **WHEN** a `kay://entity/{type}` resource read is attempted for it
- **THEN** the read fails with a typed not-found error rather than returning content

#### Scenario: the three resource tiers compose

- **WHEN** the App is built
- **THEN** `kay://entity`, `kay://entity/{type}`, and `kay://entity/{type}/{id}` are all registered on the MCP surface
- **AND** the browse tier does not shadow or alter the index or content resources

### Requirement: entity resource reads emit a read-side activity record

Each entity resource read — the `kay://entity` index, the `kay://entity/{type}` browse listing, and the `kay://entity/{type}/{id}` content read — SHALL emit exactly one read-side activity record per call when an audit emitter is configured, reusing the same auditing mechanism as entity verbs (the same redaction, latency measurement, and result labeling). Resource reads SHALL be recorded under verb names distinct from the entity verbs so the activity log distinguishes a resource read from a verb call. A read that fails (unknown type or missing id) SHALL be recorded with its error result label, not dropped. When no audit emitter is configured, recording SHALL be a no-op (identical to a verb invoked without an emitter), and the read SHALL still succeed.

#### Scenario: a successful resource read is recorded once

- **GIVEN** an audit emitter is configured and an existing entity
- **WHEN** its `kay://entity/{type}/{id}` resource is read
- **THEN** exactly one activity record is appended for that read with a success result
- **AND** it is recorded under a resource verb name distinct from `entity.read`

#### Scenario: a failed resource read is recorded with its error

- **GIVEN** an audit emitter is configured
- **WHEN** a `kay://entity/{type}/{id}` read is attempted for a missing id
- **THEN** one activity record is appended carrying an error result label

#### Scenario: index and browse reads are recorded

- **GIVEN** an audit emitter is configured
- **WHEN** the `kay://entity` index and a `kay://entity/{type}` browse resource are read
- **THEN** each appends one activity record under its own resource verb name

#### Scenario: without an emitter the read still works and records nothing

- **GIVEN** no audit emitter is configured
- **WHEN** an entity resource is read
- **THEN** the read returns its content and no activity record is appended

### Requirement: kay://intro mirrors the intro manifest

The system SHALL expose an MCP resource `kay://intro` whose read returns the default (L0)
`intro` manifest rendered as `text/markdown` from the same `IntroResult` the `intro` tool
returns: the owner, the map with its routes, the kind menu with counts, and the constitution's
global rules. It SHALL be additive: the `intro` tool stays the orientation entry point, because
an MCP client fetches a resource only when something asks it to. The resource SHALL be read-only
and MCP-only.

#### Scenario: the resource matches the tool

- **GIVEN** a vault with a profile kernel titled "Robin Vale" and two projects
- **WHEN** an MCP client reads `kay://intro` and calls `intro()`
- **THEN** the markdown names "Robin Vale", lists `project` with count 2, and lists the same routes as the tool's `map.routes`

#### Scenario: the tool stays

- **WHEN** the MCP tool list is inspected with `kay://intro` registered
- **THEN** `intro` is still a tool
