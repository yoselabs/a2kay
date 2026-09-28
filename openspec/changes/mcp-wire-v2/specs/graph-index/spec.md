## MODIFIED Requirements

### Requirement: Structured query folds the read verbs on the MCP surface

The system SHALL provide a `query({type?, parent?, backlinks_of?, outgoing_of?, where?, limit?, cursor?, transitive?})` tool that compiles to parameterized DuckDB over the node/edge/node_prop tables and returns a paginated `Page` of entity rows `{ref, type, id, title}` — no path and no URI. It SHALL fold the read verbs: `type` filters by type (as `list_`), `parent` returns the children nested in that entity (as `contains`), `backlinks_of` returns the source entities of edges into that entity (as `backlinks`), and `outgoing_of` returns the target entities of edges from that entity (as `contained_in`/`outgoing`). `parent`, `backlinks_of` and `outgoing_of` SHALL take a `type/id` ref. `where` SHALL accept any key: a structural key (`type`, `id`, `title`, `projection_status`) filters on its node column; any other key filters via a `node_prop` subquery matching that generic property. `path` SHALL NOT be a structural key: a `where` on `path` is an ordinary property key and matches only nodes that carry an authored `path` field. All values SHALL bind as query parameters, and on the generic property path both the key and the value SHALL bind as parameters, so the operation exposes no raw SQL, query-language, or string-interpolated filter. An unknown property key SHALL NOT raise; it matches only the nodes that carry that property (none, when no node does). Filters combine with logical AND. `query` is the sole MCP read-path for these folds; `list_`, `backlinks`, `contains`, `contained_in`, and `outgoing` remain available off the MCP surface (as CLI-only operator verbs, or on the job spoke), never MCP-visible.

#### Scenario: query by type folds list

- **GIVEN** five `project` entities and three `note` entities exist
- **WHEN** `query(type="project")` is called
- **THEN** exactly the five project rows are returned, paginated, each as `{ref, type, id, title}`

#### Scenario: query by parent folds contains

- **GIVEN** five ADR entities nested under project `136`
- **WHEN** `query(parent="project/136")` is called
- **THEN** the five ADR entities are returned

#### Scenario: query by backlinks_of folds backlinks

- **GIVEN** entity `project/136` has incoming link edges from three other entities
- **WHEN** `query(backlinks_of="project/136")` is called
- **THEN** the three source entities are returned

#### Scenario: path is not a structural filter

- **GIVEN** a project stored at `Projects/136-acme/README.md` with no authored `path` field
- **WHEN** `query(where={"path": "Projects/136-acme/README.md"})` is called
- **THEN** no entity is returned

#### Scenario: an unknown where field matches nothing rather than rejecting

- **WHEN** `query(where={"secret": "x"})` is called and no node carries a `secret` property
- **THEN** the call succeeds and returns no entities
- **AND** no SQL is executed with an interpolated field name
