## ADDED Requirements

### Requirement: Structured query folds the read verbs on the MCP surface

The system SHALL provide a `query({kind?, parent?, backlinks_of?, outgoing_of?, where?, limit?, cursor?})` operation that compiles to parameterized DuckDB over the node/edge tables and returns a paginated `Page` of entity summaries. It SHALL fold the read verbs: `kind` filters by kind (as `list_`), `parent` returns the children nested in that entity (as `contains`), `backlinks_of` returns the source nodes of edges into that entity (as `backlinks`), and `outgoing_of` returns the target nodes of edges from that entity (as `contained_in`/`outgoing`). `where` SHALL accept only whitelisted node columns (`kind`, `id`, `title`, `path`); an unknown key SHALL fail with `ValidationError` reason `unknown_filter_field`. All values SHALL bind as query parameters; the operation SHALL expose no raw SQL, query-language, or string-interpolated filter. Filters combine with logical AND. `query` is the sole MCP read-path for these folds; `list_`, `backlinks`, `contains`, `contained_in`, and `outgoing` remain available off the MCP surface (as CLI-only operator verbs, or on the API surface where the loopback-job spoke needs them), never MCP-visible.

#### Scenario: query by kind folds list

- **GIVEN** five `project` entities and three `note` entities exist
- **WHEN** `query(kind="project")` is called
- **THEN** exactly the five project summaries are returned, paginated

#### Scenario: query by parent folds contains

- **GIVEN** five ADR entities nested under `Projects/136-a2kay/`
- **WHEN** `query(parent="project/136")` is called
- **THEN** the five ADR entities are returned

#### Scenario: query by backlinks_of folds backlinks

- **GIVEN** entity `project/136` has incoming link edges from three other entities
- **WHEN** `query(backlinks_of="project/136")` is called
- **THEN** the three source entities are returned

#### Scenario: an unknown where field is rejected

- **WHEN** `query(where={"secret": "x"})` is called
- **THEN** the call fails with reason `unknown_filter_field`
- **AND** no SQL is executed with an interpolated field name
