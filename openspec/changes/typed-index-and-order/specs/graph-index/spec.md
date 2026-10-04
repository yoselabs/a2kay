## MODIFIED Requirements

### Requirement: A property value has one text spelling whatever YAML loaded it as

The indexer SHALL project a frontmatter scalar into `node_prop` in one text spelling per value,
whatever Python type YAML loaded it as: a boolean as `true`/`false`; an unquoted date as
`YYYY-MM-DD`; a UTC timestamp in the form a2kay writes `created`/`updated`; any other timestamp
as ISO 8601 with its offset; a string or number as its trimmed text. A date or timestamp SHALL
NOT be dropped because it is not a string. The same rule SHALL apply to each element of a list
field and to a declared default recorded for an omitted field. The text spelling is what an
equality lookup on the property matches; a declared field's typed value is recorded beside it
(see "Properties are typed from the ontology").

#### Scenario: An unquoted date is queryable

- **GIVEN** an entity whose frontmatter has `due: 2026-09-01` unquoted
- **WHEN** the vault is indexed
- **THEN** the node's `due` property is `2026-09-01` and a property lookup for that value finds it

#### Scenario: A timestamp keeps its offset

- **GIVEN** an entity with `seen: 2026-09-01T10:00:00Z` and `met: 2026-09-01T10:00:00+03:00`
- **WHEN** the vault is indexed
- **THEN** its `seen` property is `2026-09-01T10:00:00Z` and its `met` property is
  `2026-09-01T10:00:00+03:00`

#### Scenario: A date inside a list is a member

- **GIVEN** an entity with `happened: [2026-01-02]`
- **WHEN** the vault is indexed
- **THEN** a property lookup for `happened` = `2026-01-02` finds it

#### Scenario: Booleans are spelled as YAML writes them

- **GIVEN** an entity with `done: true` and a kind whose `pinned` field defaults to `false`
- **WHEN** the vault is indexed
- **THEN** its `done` property is `true` and its `pinned` property is `false`

## REMOVED Requirements

### Requirement: Structured query folds the read verbs on the MCP surface

**Reason**: Its "an unknown property key SHALL NOT raise; it matches only the nodes that carry
that property" contradicted `self-correcting-errors` and answered a misspelt filter with an
empty page that reads as "no data". Replaced by "Structured query folds the read verbs and
refuses what the ontology rules out", which keeps the folds and adds order, ranges, `total`
and a query-bound cursor.
**Migration**: A caller that relied on an undeclared `where` key returning nothing gets
`invalid_filter` with the allowed fields; filter on a declared field, or drop the key. A
`graph_query` cursor minted before this change is refused as `bad_cursor`; restart from the
first page.

## ADDED Requirements

### Requirement: Structured query folds the read verbs and refuses what the ontology rules out

The system SHALL provide a `query({type?, parent?, backlinks_of?, outgoing_of?, where?, order?, limit?, cursor?, transitive?})` operation that compiles to parameterized DuckDB over the node/edge/node_prop tables and returns a page of entity summaries with `next_cursor` and `total`, the number of entities that match whatever `limit` keeps. It SHALL fold the read verbs: `type` filters by type (as `list_`), `parent` returns the children nested in that entity (as `contains`, transitively unless `transitive=False`), `backlinks_of` returns the source nodes of edges into that entity (as `backlinks`), and `outgoing_of` returns the target nodes of edges from that entity (as `contained_in`/`outgoing`). `query` is the sole MCP read-path for these folds; `list_`, `backlinks`, `contains`, `contained_in`, and `outgoing` remain off the MCP surface.

A `where` key SHALL name a field of the kind in `type` (or, without `type`, of any registered kind, inline kinds included), a structural node column (`type`, `id`, `title`, `path`, `projection_status`), `created`, `updated`, or `when`; it MAY carry an operator suffix: `=` (none), `!=`, `>=`, `>`, `<=`, `<`. Comparison SHALL follow the field's declared type: a `datetime` field, `created`, `updated` and `when` compare as time spans, where a partial date is its whole span (`"2026-07"` is July), equality is overlap, `>=` and `<` compare span starts, `>` means after the whole span and `<=` means starting before it ends; an `int` field compares as a number; an ordered enum compares by rank; any other field compares as text, where only `=` and `!=` apply. A list field matches when any element does. A kind's declared default counts as its value when the entity omits the field. Filters combine with logical AND. All values and keys SHALL bind as query parameters, so the operation exposes no raw SQL or string-interpolated filter.

`order` SHALL accept `when`, `created`, `updated`, `id`, `title`, `type`, `path`, `uri` or a scalar field of the kinds in scope, with a leading `-` for descending; without it the order is by uri. Rows SHALL page by keyset on `(sort value, uri)` with missing values last, so each entity appears once across pages. A cursor SHALL be bound to the query that minted it: replayed against another `type`, `parent`, link, `where`, `order` or `transitive`, it SHALL be refused with reason `cursor_mismatch`; a cursor not minted by this scheme SHALL be refused with reason `bad_cursor`.

A filter the ontology rules out SHALL be refused, never answered with an empty page. An unregistered `type` SHALL raise `UnknownTypeError` with the registered set. Every other problem SHALL raise one `ValidationError` with `details.reason = "invalid_filter"` and `details.findings`, one per problem, each naming `check`, `field`, `reason` and, where a valid set exists, `allowed`: `undeclared_field` (allowed: the filterable fields in scope), `invalid_value` (allowed: the enum), `bad_operator` (a range on a field that is not ordered), `type_coerce` (a time or number that does not parse), `not_filterable` (`extra` or a dotted path into it). An `order` naming no sortable field SHALL be refused with reason `bad_order` and the allowed names. A free value no entity holds still matches nothing.

#### Scenario: query by type folds list

- **GIVEN** five `project` entities and three `note` entities exist
- **WHEN** `query(type="project")` is called
- **THEN** exactly the five project summaries are returned, paginated, with `total` five

#### Scenario: query by parent folds contains

- **GIVEN** five ADR entities nested under `Projects/136-a2kay/`
- **WHEN** `query(parent="project/136")` is called
- **THEN** the five ADR entities are returned

#### Scenario: query by backlinks_of folds backlinks

- **GIVEN** entity `project/136` has incoming link edges from three other entities
- **WHEN** `query(backlinks_of="project/136")` is called
- **THEN** the three source entities are returned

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

### Requirement: Properties are typed from the ontology

Besides its text, each `node_prop` row SHALL carry a typed value taken from the field's declaration, never from what YAML guessed: an `int` field as a number; an ordered enum as its rank (weakest first); a `datetime` field and the `created`/`updated` stamps as a naive-UTC time span `[lo, hi)` at the value's precision (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`, or an instant, a timezone-aware instant converted to UTC). A `string` field SHALL stay text even when YAML loaded a date. A declared default SHALL be typed the same way.

#### Scenario: A declared field is indexed typed

- **GIVEN** a call with `recorded_at: 2026-07-09T13:00:00+03:00`, `duration_sec: 1800` and `strength: asserted`
- **WHEN** it is indexed
- **THEN** `recorded_at` starts at 2026-07-09 10:00 UTC, `duration_sec` is the number 1800, and `strength` is the rank of `asserted`
- **AND** its `created` stamp is a time span too

#### Scenario: An untyped property table is rebuilt

- **GIVEN** a graph index created before properties were typed
- **WHEN** the store opens at the new schema version
- **THEN** the property table is recreated with its typed columns and every entity re-derives once

### Requirement: Every node has a domain time

Each node SHALL carry `when`: the first non-empty field among its kind's declared `time:` fields, else its `created` stamp, as a time span. It SHALL record `when_source` = `created` when the fallback was used. A query row SHALL carry `when` at its precision and, when the fallback was used, `when_source`. `when` SHALL be filterable and orderable across kinds.

#### Scenario: when is the kind's time field, else created

- **GIVEN** a capture with `arrived_at: 2026-07-02T09:00:00Z` and a capture with no `arrived_at`
- **WHEN** `query(type="capture")` is called
- **THEN** the first row's `when` is `2026-07-02T09:00:00Z` with no `when_source`
- **AND** the second row's `when` is its `created`, with `when_source` `created`

#### Scenario: when crosses kinds

- **GIVEN** a capture that arrived 2026-07-02, a capture that arrived 2026-05-02, and a call recorded 2026-07-10
- **WHEN** `query(where={"when": "2026-07"}, order="when")` is called
- **THEN** the July capture then the call are returned
