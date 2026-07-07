## ADDED Requirements

### Requirement: The node index carries generic properties for filtering

The system SHALL maintain a `node_prop(node_uri, key, value)` table and the indexer
SHALL project into it every scalar or list-of-scalar frontmatter field of each node,
excluding the structural fields already held as node columns (`id`, `type`, `title`,
`path`) and the nested `statements` block. A list field SHALL produce one row per
element, so a membership filter matches any element. The projection SHALL be rebuilt
with its node on every upsert (replace-all), keeping it in lockstep with the
frontmatter, and it is rebuildable from files, so an existing index gains the table
and repopulates on reindex with no data migration. The system SHALL also expose a
single-property write path so a derived value that is not an authored frontmatter
field can be stored on a node.

#### Scenario: A scalar frontmatter field becomes a queryable property

- **GIVEN** a company entity whose frontmatter has `country: Kazakhstan`
- **WHEN** the vault is indexed
- **THEN** `query(where={"country": "Kazakhstan"})` returns that company

#### Scenario: A list field matches any member

- **GIVEN** an entity whose frontmatter has `tags: ["a", "b"]`
- **WHEN** the vault is indexed
- **THEN** `query(where={"tags": "b"})` returns that entity

#### Scenario: Structural fields are not duplicated as properties

- **GIVEN** an entity of type `note`
- **WHEN** the vault is indexed
- **THEN** the node has no `node_prop` row whose key is `type`, `id`, `title`, or `path`

#### Scenario: A derived property is written and queryable

- **WHEN** a derived property `basis=documented` is set on a node
- **THEN** `query(where={"basis": "documented"})` returns that node

#### Scenario: Re-indexing an edited field replaces its property rows

- **GIVEN** an entity indexed with `country: Kazakhstan`
- **WHEN** its `country` is changed to `Turkey` and the vault is re-indexed
- **THEN** `query(where={"country": "Turkey"})` returns it and
  `query(where={"country": "Kazakhstan"})` does not

## MODIFIED Requirements

### Requirement: Structured query folds the read verbs on the MCP surface

The system SHALL provide a `query({type?, parent?, backlinks_of?, outgoing_of?, where?, limit?, cursor?})` operation that compiles to parameterized DuckDB over the node/edge/node_prop tables and returns a paginated `Page` of entity summaries. It SHALL fold the read verbs: `type` filters by type (as `list_`), `parent` returns the children nested in that entity (as `contains`), `backlinks_of` returns the source nodes of edges into that entity (as `backlinks`), and `outgoing_of` returns the target nodes of edges from that entity (as `contained_in`/`outgoing`). `where` SHALL accept any key: a structural key (`type`, `id`, `title`, `path`, `projection_status`) filters on its physical node column; any other key filters via a `node_prop` subquery matching that generic property. All values SHALL bind as query parameters, and on the generic property path both the key and the value SHALL bind as parameters, so the operation exposes no raw SQL, query-language, or string-interpolated filter. An unknown property key SHALL NOT raise; it matches only the nodes that carry that property (none, when no node does). Filters combine with logical AND. `query` is the sole MCP read-path for these folds; `list_`, `backlinks`, `contains`, `contained_in`, and `outgoing` remain available off the MCP surface (as CLI-only operator verbs, or on the API surface where the loopback-job spoke needs them), never MCP-visible.

#### Scenario: query by type folds list

- **GIVEN** five `project` entities and three `note` entities exist
- **WHEN** `query(type="project")` is called
- **THEN** exactly the five project summaries are returned, paginated

#### Scenario: query by parent folds contains

- **GIVEN** five ADR entities nested under `Projects/136-a2kay/`
- **WHEN** `query(parent="project/136")` is called
- **THEN** the five ADR entities are returned

#### Scenario: query by backlinks_of folds backlinks

- **GIVEN** entity `project/136` has incoming link edges from three other entities
- **WHEN** `query(backlinks_of="project/136")` is called
- **THEN** the three source entities are returned

#### Scenario: an unknown where field matches nothing rather than rejecting

- **WHEN** `query(where={"secret": "x"})` is called and no node carries a `secret` property
- **THEN** the call succeeds and returns no entities
- **AND** no SQL is executed with an interpolated field name
