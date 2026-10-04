## MODIFIED Requirements

### Requirement: Structured query folds the read verbs and refuses what the ontology rules out

The system SHALL provide a `query({type?, parent?, backlinks_of?, outgoing_of?, where?, limit?, cursor?, transitive?})` tool that compiles to parameterized DuckDB over the node/edge/node_prop tables and returns a paginated `Page` of entity rows `{ref, type, id, title}` — no path and no URI. It SHALL fold the read verbs: `type` filters by type (as `list_`), `parent` returns the children nested in that entity (as `contains`), `backlinks_of` returns the source entities of edges into that entity (as `backlinks`), and `outgoing_of` returns the target entities of edges from that entity (as `contained_in`/`outgoing`). `parent`, `backlinks_of` and `outgoing_of` SHALL take a `type/id` ref. `where` SHALL accept any key: a structural key (`type`, `id`, `title`, `projection_status`) filters on its node column; any other key filters via a `node_prop` subquery matching that generic property. `path` SHALL NOT be a structural key: a `where` on `path` is an ordinary property key and matches only nodes that carry an authored `path` field. All values SHALL bind as query parameters, and on the generic property path both the key and the value SHALL bind as parameters, so the operation exposes no raw SQL, query-language, or string-interpolated filter. Filters combine with logical AND. `query` is the sole MCP read-path for these folds; `list_`, `backlinks`, `contains`, `contained_in`, and `outgoing` remain available off the MCP surface (as CLI-only operator verbs, or on the job spoke), never MCP-visible.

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

#### Scenario: an unknown where field is refused with the allowed fields

- **WHEN** `query(type="capture", where={"state": "new"})` is called and `capture` has no `state` field
- **THEN** it raises `ValidationError` with `details.reason == "invalid_filter"`
- **AND** its one finding has `check` `undeclared_field`, `field` `state`, and `allowed` including `status`, `arrived_at`, `when`, `created` and `title`
- **AND** no SQL is executed with an interpolated field name

#### Scenario: a value outside the enum is refused with the enum

- **WHEN** `query(type="capture", where={"status": "untriaged"})` is called
- **THEN** its finding has `check` `invalid_value` and `allowed` `["new", "parked", "triaged", "absorbed", "dropped"]`

#### Scenario: extra is not filterable

- **WHEN** `query(type="capture", where={"extra.k_frontmatter.date": "2026-07-01"})` is called
- **THEN** its finding has `check` `not_filterable`

#### Scenario: a partial date is its whole span

- **GIVEN** captures that arrived on 2026-06-30, 2026-07-01, 2026-07-31 and 2026-08-01
- **WHEN** `query(type="capture", where={"arrived_at": "2026-07"})` is called
- **THEN** exactly the two July captures are returned
- **AND** `where={"arrived_at>=": "2026-07-01", "arrived_at<": "2026-08"}` returns the same two

#### Scenario: order by when, both ways, counted

- **GIVEN** captures that arrived on 2026-07-20, 2026-06-01 and 2026-07-03
- **WHEN** `query(type="capture", order="when")` and `query(type="capture", order="-when", limit=2)` are called
- **THEN** the first returns them oldest first
- **AND** the second returns the two latest, latest first, with `total` three

#### Scenario: a cursor from another query is refused

- **GIVEN** a cursor returned by `query(type="capture", order="when", limit=1)`
- **WHEN** it is passed to `query(type="capture", order="-when", limit=1, cursor=...)`
- **THEN** it raises `ValidationError` with `details.reason == "cursor_mismatch"`

#### Scenario: an unknown order is refused

- **WHEN** `query(type="capture", order="-priority")` is called
- **THEN** it raises with `details.reason == "bad_order"` and `details.allowed` including `when`
