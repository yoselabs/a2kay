## MODIFIED Requirements

### Requirement: Structured query folds the read verbs and refuses what the ontology rules out

The system SHALL provide a `query({text?, type?, parent?, backlinks_of?, outgoing_of?, edge?, where?, order?, facet?, limit?, cursor?, transitive?})` operation — the MCP tool `find`, the CLI `a2kay graph query`, the spoke `graph_query` — that compiles to parameterized DuckDB over the node/edge/node_prop tables and returns a page of entity rows with `next_cursor` and `total`, the number of entities that match whatever `limit` keeps. A row SHALL be `{ref, type, id, title}`, plus `when` and `when_source` as "Every node has a domain time" says, `summary` as "A row carries its kind's summary" says, and, when `text` is given, `match`, `snippet` and `hits` (vault-search); no path and no URI. A row for an inline item SHALL carry `derived_from`, the ref of the entity that holds it. It SHALL fold the read verbs: `type` (one kind or a list) filters by kind (as `list_`), `parent` returns the children nested in that entity (as `contains`, transitively unless `transitive=False`), `backlinks_of` returns the source entities of edges into that entity (as `backlinks`), and `outgoing_of` returns the target entities of edges from that entity (as `contained_in`/`outgoing`). `edge` narrows `backlinks_of` and `outgoing_of` to edges of that type (a link field's name, `mention`, or `contained_in`), so every owner of an entity is `find(backlinks_of=…, edge="owner")`; an `edge` the ontology does not know for the kinds in scope SHALL be an `invalid_filter` finding with check `undeclared_edge` and `allowed` the known edge types, and an `edge` with neither `backlinks_of` nor `outgoing_of` SHALL fail `invalid_argument` (`details.argument == "edge"`). `parent`, `backlinks_of` and `outgoing_of` SHALL take a ref or a name (mcp-surface). `find` is the sole MCP read-path for these folds and for text search; `list_`, `backlinks`, `contains`, `contained_in`, `outgoing` and `search` remain off the MCP surface.

A `where` key SHALL name a field of the kinds in `type` (or, without `type`, of any registered kind, inline kinds included), a structural node column (`type`, `id`, `title`, `projection_status`), `created`, `updated`, or `when`; it MAY carry an operator suffix: `=` (none), `!=`, `>=`, `>`, `<=`, `<`. `path` SHALL NOT be a structural key. Comparison SHALL follow the field's declared type: a `datetime` field, `created`, `updated` and `when` compare as time spans, where a partial date is its whole span (`"2026-07"` is July), equality is overlap, `>=` and `<` compare span starts, `>` means after the whole span and `<=` means starting before it ends; an `int` field compares as a number; an ordered enum compares by rank; any other field compares as text, where only `=` and `!=` apply. A value `@<class>` on an enum field that declares lifecycle classes SHALL match the values of that class (ontology-engine). A list field matches when any element does. A kind's declared default counts as its value when the entity omits the field. Filters combine with logical AND and apply before any text ranking. All values and keys SHALL bind as query parameters, so the operation exposes no raw SQL or string-interpolated filter.

`order` SHALL accept `when`, `created`, `updated`, `id`, `title`, `type` or a scalar field of the kinds in scope, with a leading `-` for descending; without it the order is by `ref`, or, when `text` is given, by match tier (vault-search). With both `text` and `order`, `order` SHALL apply over the `name` and `text` rows and no `related` row SHALL be returned. Rows SHALL page by keyset on `(sort value, ref)` with missing values last, so each entity appears once across pages. A cursor SHALL be bound to the query that minted it: replayed against another `text`, `type`, `parent`, link, `edge`, `where`, `order`, `facet` or `transitive`, it SHALL be refused with `cursor_mismatch`; a cursor not minted by this scheme SHALL be refused with `invalid_argument` (`details.argument == "cursor"`).

A filter the ontology rules out SHALL be refused, never answered with an empty page. An unregistered `type` SHALL fail `unknown_type` with the registered set. Every other filter problem SHALL fail one `invalid_filter` whose `details.findings` hold one finding per problem, each naming `check`, `field`, `reason` and, where a valid set exists, `allowed`: `undeclared_field` (allowed: the filterable fields in scope), `invalid_value` (allowed: the enum, or the lifecycle classes for an `@` value), `bad_operator` (a range on a field that is not ordered), `type_coerce` (a time or number that does not parse), `not_filterable` (`extra` or a dotted path into it). An `order` naming no sortable field SHALL fail `bad_order` with the allowed names. A free value no entity holds still matches nothing.

#### Scenario: query by type folds list

- **GIVEN** five `project` entities and three `note` entities exist
- **WHEN** `find(type="project")` is called
- **THEN** exactly the five project rows are returned, each as `{ref, type, id, title, …}`, with `total` five

#### Scenario: query by parent folds contains

- **GIVEN** five ADR entities nested under project `136`
- **WHEN** `find(parent="project/136")` is called
- **THEN** the five ADR entities are returned

#### Scenario: query by backlinks_of folds backlinks

- **GIVEN** entity `project/136` has incoming link edges from three other entities
- **WHEN** `find(backlinks_of="project/136")` is called
- **THEN** the three source entities are returned

#### Scenario: edge narrows a link walk

- **GIVEN** person `12` named in the `owner` field of projects `1` and `2` and mentioned in the body of project `3`
- **WHEN** `find(backlinks_of="person/12", edge="owner")` is called
- **THEN** projects `1` and `2` are returned, with `total` two
- **AND** `find(backlinks_of="person/12", edge="sponsor")` fails `invalid_filter` with a finding `check` `undeclared_edge` whose `allowed` includes `owner` and `mention`

#### Scenario: path is not a filter

- **GIVEN** a project stored at `Projects/136-acme/README.md` with no authored `path` field
- **WHEN** `find(type="project", where={"path": "Projects/136-acme/README.md"})` is called
- **THEN** it fails `invalid_filter` with a finding `check` `undeclared_field`, `field` `path`

#### Scenario: an unknown where field is refused with the allowed fields

- **WHEN** `find(type="capture", where={"state": "new"})` is called and `capture` has no `state` field
- **THEN** it fails `invalid_filter`
- **AND** its one finding has `check` `undeclared_field`, `field` `state`, and `allowed` including `status`, `arrived_at`, `when`, `created` and `title`
- **AND** no SQL is executed with an interpolated field name

#### Scenario: a value outside the enum is refused with the enum

- **WHEN** `find(type="capture", where={"status": "untriaged"})` is called
- **THEN** its finding has `check` `invalid_value` and `allowed` `["new", "parked", "triaged", "absorbed", "dropped"]`

#### Scenario: a lifecycle class matches its values

- **GIVEN** `capture.status` declares the class `open: [new, parked]`, and captures with status `new`, `parked` and `triaged`
- **WHEN** `find(type="capture", where={"status": "@open"})` is called
- **THEN** the `new` and the `parked` capture are returned

#### Scenario: extra is not filterable

- **WHEN** `find(type="capture", where={"extra.k_frontmatter.date": "2026-07-01"})` is called
- **THEN** its finding has `check` `not_filterable`

#### Scenario: a partial date is its whole span

- **GIVEN** captures that arrived on 2026-06-30, 2026-07-01, 2026-07-31 and 2026-08-01
- **WHEN** `find(type="capture", where={"arrived_at": "2026-07"})` is called
- **THEN** exactly the two July captures are returned
- **AND** `where={"arrived_at>=": "2026-07-01", "arrived_at<": "2026-08"}` returns the same two

#### Scenario: order by when, both ways, counted

- **GIVEN** captures that arrived on 2026-07-20, 2026-06-01 and 2026-07-03
- **WHEN** `find(type="capture", order="when")` and `find(type="capture", order="-when", limit=2)` are called
- **THEN** the first returns them oldest first
- **AND** the second returns the two latest, latest first, with `total` three

#### Scenario: text and order together drop the related tier

- **GIVEN** calls of 2026-07-02 and 2026-07-09 that say "Fabrikam" and a call that does not
- **WHEN** `find(text="Fabrikam", type="call", order="-when")` is called
- **THEN** it returns the 2026-07-09 call then the 2026-07-02 call, both `match` `text`, with `total` two, and no `related` row

#### Scenario: a cursor from another query is refused

- **GIVEN** a cursor returned by `find(type="capture", order="when", limit=1)`
- **WHEN** it is passed to `find(type="capture", order="-when", limit=1, cursor=...)`
- **THEN** it fails `cursor_mismatch`

#### Scenario: order by title, both ways

- **GIVEN** projects titled "Acme Rollout", "Fabrikam Pilot" and "Contoso Move"
- **WHEN** `find(type="project", order="title")` and `find(type="project", order="-title")` are called
- **THEN** the first returns Acme, Contoso, Fabrikam and the second the reverse

#### Scenario: an unknown order is refused

- **WHEN** `find(type="capture", order="-priority")` is called
- **THEN** it fails `bad_order` with `details.allowed` including `when`

## ADDED Requirements

### Requirement: A query can count its rows by one field

`query` (`find`) SHALL accept `facet`: one field name the `where` rules would accept as a key,
or `type`. With `facet`, the page SHALL carry `facets = {field, values}`, where `values` holds
up to 20 `{value, count}` over the whole match set — not only the rows `limit` keeps — ordered
by count descending, then value. A link field's value SHALL be its ref; a list field SHALL count
each element; entities with no value SHALL be counted under the value `null`. With `text`, the
counted set SHALL be the `name` and `text` rows. A `facet` that names no filterable field SHALL
fail `invalid_argument` with `details.argument == "facet"` and `details.allowed`.

#### Scenario: counts by status over the whole set

- **GIVEN** seven captures `new`, three `parked` and two `triaged`
- **WHEN** `find(type="capture", facet="status", limit=1)` is called
- **THEN** one row is returned and `facets` is `{field: "status", values: [{value: "new", count: 7}, {value: "parked", count: 3}, {value: "triaged", count: 2}]}`

#### Scenario: counts by kind

- **GIVEN** two calls and one decision that say "Fabrikam"
- **WHEN** `find(text="Fabrikam", facet="type")` is called
- **THEN** `facets.values` is `[{value: "call", count: 2}, {value: "decision", count: 1}]`

#### Scenario: an unknown facet is refused

- **WHEN** `find(type="capture", facet="mood")` is called
- **THEN** it fails `invalid_argument` with `details.argument == "facet"` and `details.allowed` including `status`

### Requirement: A row carries its kind's summary

A row of a kind that declares `summary` (ontology-engine) SHALL carry `summary`: one string
joining `field=value` for each listed field in the declared order with ` · `, the kind's
default applied when the entity omits the field, a field with no value left out, and a link
value written as its ref. It SHALL be built from the index without opening any entity's file.
A row of a kind that declares no `summary`, or whose listed fields are all empty, SHALL carry
no `summary`.

#### Scenario: a project row summarizes itself

- **GIVEN** `project` declares `summary: [status, horizon, part_of]` and a project with `status: active`, `part_of: project/12` and no `horizon`, whose kind defaults `horizon` to `bounded`
- **WHEN** `find(type="project")` returns it
- **THEN** its row's `summary` is `status=active · horizon=bounded · part_of=project/12`

#### Scenario: summaries need no file read

- **GIVEN** a store that refuses every document read
- **WHEN** `find(type="project")` is called
- **THEN** the rows carry their summaries and no document was read

### Requirement: The roots of the tree are parent "/"

`find(parent="/")` SHALL return the entities that sit under no other entity: no
`contained_in` edge from them, and no inline item. It SHALL combine with every other filter
(`type`, `where`, `order`, `text`, `facet`), and SHALL be the one spelling of "no parent" — no
new parameter. `"/"` is not a ref or a name, so it is never resolved.

#### Scenario: the roots of one kind

- **GIVEN** project `1` at the root, project `2` at the root, and decision `3` under project `1`
- **WHEN** `find(parent="/")` is called
- **THEN** projects `1` and `2` are returned and decision `3` is not
- **AND** `find(parent="/", type="decision")` returns no row

### Requirement: A row naming a container carries its child count

A `find` row, a `read`'s `ancestors` row and a `read`'s `links` row SHALL carry `children`,
the number of entities directly contained in the entity it names (`contained_in` edges into
it), when that number is above zero, and SHALL leave it out otherwise. The counts for one
response SHALL come from one graph query, never one query per row.

#### Scenario: a container row says how many children it has

- **GIVEN** project `1` holding three decisions, and project `2` holding none
- **WHEN** `find(type="project")` is called
- **THEN** project `1`'s row has `children` 3 and project `2`'s row has no `children`

#### Scenario: a breadcrumb row carries the count

- **WHEN** one of those decisions is read
- **THEN** its `ancestors` row for project `1` has `children` 3
