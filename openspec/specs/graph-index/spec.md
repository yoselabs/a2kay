# graph-index Specification

## Purpose
TBD - created by archiving change a2kay-foundation. Update Purpose after archive.
## Requirements
### Requirement: Graph index persists as DuckDB sidecar

The system SHALL maintain a derived graph index in a DuckDB sidecar file at `$A2KIT_CONFIG_HOME/a2kay/<instance>/graph.duckdb`. The index is derived from vault frontmatter and body parse; it is fully rebuildable from files via `admin.reindex`. No graph data is canonical — files always are.

#### Scenario: Index rebuilt from vault

- **WHEN** the DuckDB sidecar is deleted and `admin.reindex()` is called
- **THEN** the graph index is rebuilt by scanning the vault
- **AND** subsequent `graph.backlinks` calls return the same results as before deletion

### Requirement: Edges carry origin, source_span, and confidence

The system SHALL store every graph edge with these fields: `origin` (one of `wikilink`, `frontmatter_ref`, `pending`; reserves `extracted`, `proposed` for v0.2+), `source_span` (file path + start_char + end_char), `confidence` (float 0..1 or null; null for explicit links), `source_node`, `target_node` (nullable when pending), `edge_type` (e.g., `contains`, `references`, `of`, `attachment_of`).

#### Scenario: Wikilink edge populated

- **GIVEN** ADR-0001 body contains `[[a2kit]]` at char offset 1234..1241
- **WHEN** the vault is indexed
- **THEN** an edge exists with `source_node=adr:0001`, `target_node=a2kit`, `origin=wikilink`, `source_span={file: "…/0001.md", start_char: 1234, end_char: 1241}`, `confidence=null`

#### Scenario: Pending ref records target name

- **GIVEN** ADR-0001 body contains `[[Globex]]` and no entity with id `globex` exists
- **WHEN** the vault is indexed
- **THEN** an edge exists with `source_node=adr:0001`, `target_node=null`, `origin=pending`, `target_name_text="Globex"`

### Requirement: Backlinks query filterable by edge origin

The system SHALL, on `graph.backlinks(type, id, origin?)`, return all incoming edges to the entity. The `origin` parameter filters by edge origin; absence returns all origins.

#### Scenario: Default backlinks include wikilinks and frontmatter refs

- **GIVEN** project P136 has 3 incoming wikilink edges and 5 incoming frontmatter refs
- **WHEN** `graph.backlinks(type="project", id="P136")` is called
- **THEN** the response contains all 8 edges

#### Scenario: Filtered backlinks by origin

- **WHEN** `graph.backlinks(type="project", id="P136", origin="frontmatter_ref")` is called in the same setup
- **THEN** the response contains exactly the 5 frontmatter ref edges

### Requirement: Broken refs returns enriched diagnosis

The system SHALL, on `graph.broken_refs(scope?)`, return a list of pending references. Each entry MUST include: `source_uri`, `link_text`, `position` (file + line + col), `reason` (one of `not_found`, `scope_denied`, `wrong_type`), and `suggested_targets` (list of `{uri, score}` from fuzzy match).

#### Scenario: Broken ref carries fuzzy suggestions

- **GIVEN** a body link `[[Globex Inc]]` exists; no entity with id `globex-inc` exists; an entity `companies/globex` exists
- **WHEN** `graph.broken_refs()` is called
- **THEN** the result contains an entry with `link_text="Globex Inc"`, `reason="not_found"`, and `suggested_targets` includes `{uri: "kay://entity/companies/globex", score: <0..1>}`

### Requirement: Validate vault returns grouped warnings

The system SHALL, on `graph.validate_vault(filter?)`, return a report grouping ValidationService warnings by entity. Each entry: `entity_uri`, `warnings: [{check, reason, severity, details}]`. The report MUST distinguish required-field, required-relation, broken-ref, type-coerce, and schema-drift checks.

#### Scenario: Vault report aggregates all warnings

- **GIVEN** 3 projects lack a `timeline` required relation
- **AND** 2 ADRs have a broken `[[link]]`
- **WHEN** `graph.validate_vault()` is called
- **THEN** the report lists 5 entities with 5 total warnings, correctly labeled by check type

### Requirement: contained_in and contains expose folder edges

The system SHALL maintain a `contained_in` / `contains` edge for every entity nested inside another entity's folder. For example, an ADR file under `Projects/P136/decisions/` has a `contained_in: P136` edge. Conversely, `graph.contains(type, id)` lists the nested entities.

#### Scenario: Project lists its ADRs

- **GIVEN** 5 ADR files exist under `Projects/136-a2kay/decisions/`
- **WHEN** `graph.contains(type="project", id="136")` is called
- **THEN** all 5 ADR entities are returned

### Requirement: Walk is bounded BFS, unique-node, 1-hop default

The system SHALL, on `graph.walk(start, steps?, edge_filter?)`, traverse outgoing and incoming edges from `start`, returning visited nodes and edges. Default `steps=1`. Cycles are handled by unique-node tracking (each node visited at most once). `edge_filter` accepts a list of `edge_type` values to constrain traversal.

#### Scenario: 1-hop walk returns immediate neighbors

- **GIVEN** project P136 has 3 outgoing wikilinks and 2 incoming backlinks
- **WHEN** `graph.walk(start="project:P136")` is called
- **THEN** the response contains 5 unique neighbor nodes and 5 edges

### Requirement: Proposed edges endpoint exists empty in v0.1

The system SHALL expose `graph.proposed_edges()` returning an empty list in v0.1. The endpoint reserves the namespace for v0.2+ NER outputs. Calling it does NOT error; it simply returns `[]`.

#### Scenario: Proposed edges empty in v0.1

- **WHEN** `graph.proposed_edges()` is called on a freshly built a2kay
- **THEN** the response is `[]`

### Requirement: Entity classification extracts id/slug non-greedily

The system SHALL extract `{id}` and `{slug}` (and any adjacent single-segment placeholders) from a path such that a leading placeholder captures the minimal leading token and a following placeholder absorbs the remainder. Reverse-matching a `file_pattern` MUST NOT let an earlier placeholder greedily consume separator-delimited tokens that belong to a later placeholder.

#### Scenario: Multi-hyphen slug does not bleed into id

- **GIVEN** a type registered with `file_pattern="Projects/{id}-{slug}/README.md"`
- **WHEN** the indexer classifies `Projects/140-agent-bootstrap-and-discovery/README.md`
- **THEN** it extracts `id="140"` and `slug="agent-bootstrap-and-discovery"`

#### Scenario: Single-token name still parses

- **GIVEN** the same type
- **WHEN** the indexer classifies `Projects/136-a2kay/README.md`
- **THEN** it extracts `id="136"` and `slug="a2kay"`

### Requirement: Entity classification matches literal segments case-insensitively

The system SHALL match the literal segments of a `file_pattern` (e.g. a trailing `README.md`) case-insensitively when reverse-matching a path, so casing variants from externally-authored or imported vaults still classify as entities rather than orphans. The forward path resolution (`entity.create`) is unaffected and still writes the canonical casing declared in the pattern.

#### Scenario: Lowercase readme.md matches a README.md pattern

- **GIVEN** a type registered with `file_pattern="People/{id}-{slug}/README.md"`
- **WHEN** the indexer classifies `People/114-gregg/readme.md`
- **THEN** the file is classified as that type with `id="114"`, `slug="gregg"` (not reported as an orphan)

### Requirement: Type resolution is deterministic when frontmatter does not decide

The system SHALL resolve an entity's type by trusting the frontmatter `type` first when its `file_pattern` matches the path. When frontmatter does not decide (absent, or its pattern does not match) and more than one registered `file_pattern` matches the path, the system SHALL select deterministically: the most specific pattern (greatest total literal-character length) wins, ties broken by lexicographically smallest type name. Resolution MUST NOT depend on schema registration order.

#### Scenario: Most-specific pattern wins regardless of registration order

- **GIVEN** two types whose patterns both match a path, registered in either order
- **WHEN** the indexer classifies that path with no deciding frontmatter `type`
- **THEN** the type whose pattern has more literal (non-placeholder) characters is chosen, and the same path always resolves to the same type across runs

### Requirement: Foldering resolution keys on composition cardinality

The system SHALL resolve a child entity's on-disk location so that a child whose composition maximum is 1 is placed as a flat file per its `file_pattern`, and a child whose composition maximum is greater than 1 is placed inside the grouping folder declared by its `file_pattern`. The grouping folder is not eagerly created; it materializes on disk when the first child of that type is written (git does not track empty folders). Existing `{parent_path}` resolution is unchanged; this requirement fixes the interpretation of cardinality when resolving the target path.

#### Scenario: First card-n child materializes the grouping folder

- **GIVEN** `project` composition gives `adr` a maximum greater than 1 with `file_pattern="{parent_path}/decisions/{n:04}-{slug}.md"`
- **WHEN** the first `adr` is created under a project that has no `decisions/` folder yet
- **THEN** the adr file is written under `{parent_path}/decisions/` and the folder now exists

#### Scenario: card-1 child stays flat, no folder

- **GIVEN** `project` composition gives `timeline` a maximum of 1 with `file_pattern="{parent_path}/timeline.md"`
- **WHEN** a project's `timeline` is created
- **THEN** the timeline is written as `{parent_path}/timeline.md` with no per-type folder introduced

### Requirement: Folder/path id is authoritative over the frontmatter id

The system SHALL derive a node's identity by preferring the **`{id}` captured from the file path** (the folder/name) over the frontmatter `id`. The precedence order is: the `{id}` path capture, then the frontmatter `id`, then the `{slug}` capture, then the file stem. The chosen source is **canonicalized** — an all-digit id keys on its unpadded integer form (`085` → `85`) — so a padded folder and a bare-integer frontmatter id are one identity. The folder is the authoritative, human-navigated source of truth; the frontmatter `id` is a secondary, re-syncable field. A type whose `file_pattern` captures no `{id}` (keyed by slug/path only) falls through to the frontmatter id, then the slug.

#### Scenario: Folder id wins over a disagreeing frontmatter id

- **GIVEN** a node at `Projects/052-x/README.md` with frontmatter `id: 42`
- **WHEN** it is classified
- **THEN** its identity is `52` (the canonical folder id), not `42` (the frontmatter id)
- **AND** the disagreement is surfaced as an `id_mismatch` finding (per validation-service)

#### Scenario: Numeric identity ignores zero-padding

- **GIVEN** a node in folder `Projects/085-x` with frontmatter `id: 85`
- **WHEN** it is classified
- **THEN** its identity is the canonical `85` (the padded folder and the bare-integer frontmatter id are the same node, no mismatch)

#### Scenario: Slug rename keeps identity; only renumber changes it

- **GIVEN** a node at `Projects/085-a2kay/README.md` with identity `85`
- **WHEN** the folder is renamed out-of-band to `Projects/085-a2kay-engine/` (slug only, `{id}` unchanged) and the vault is reindexed
- **THEN** the node still has id `85` (the `{id}` capture is unchanged, so id-anchored links stay valid)

#### Scenario: Frontmatter id used when the pattern captures no path id

- **GIVEN** a type whose `file_pattern` captures no `{id}` but whose file has a frontmatter `id`
- **WHEN** it is classified
- **THEN** its id is taken from the frontmatter id (then slug), canonicalized

### Requirement: Structured query folds the read verbs on the MCP surface

The system SHALL provide a `query({type?, parent?, backlinks_of?, outgoing_of?, where?, limit?, cursor?})` operation that compiles to parameterized DuckDB over the node/edge tables and returns a paginated `Page` of entity summaries. It SHALL fold the read verbs: `type` filters by type (as `list_`), `parent` returns the children nested in that entity (as `contains`), `backlinks_of` returns the source nodes of edges into that entity (as `backlinks`), and `outgoing_of` returns the target nodes of edges from that entity (as `contained_in`/`outgoing`). `where` SHALL accept only whitelisted node columns (`type`, `id`, `title`, `path`); an unknown key SHALL fail with `ValidationError` reason `unknown_filter_field`. All values SHALL bind as query parameters; the operation SHALL expose no raw SQL, query-language, or string-interpolated filter. Filters combine with logical AND. `query` is the sole MCP read-path for these folds; `list_`, `backlinks`, `contains`, `contained_in`, and `outgoing` remain available off the MCP surface (as CLI-only operator verbs, or on the API surface where the loopback-job spoke needs them), never MCP-visible.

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

#### Scenario: an unknown where field is rejected

- **WHEN** `query(where={"secret": "x"})` is called
- **THEN** the call fails with reason `unknown_filter_field`
- **AND** no SQL is executed with an interpolated field name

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

### Requirement: The node index carries aliases and legal_name for resolution

The graph indexer SHALL load an entity's `legal_name` and each of its `aliases` from frontmatter into a generic resolution-key index, so each is independently matchable by equality. These are resolution keys, NOT per-field node columns — the field's canonical home is the entity frontmatter; the index is only what link resolution consults, and it is keyed generically (not field-named) so new identity strings never require a schema change. The index is rebuilt with the node on every upsert (replace-all). A reindex over a vault whose entities carry these fields MUST make every value resolvable; an entity without them indexes exactly as before (no keys added).

#### Scenario: Aliases and legal_name are indexed as resolution keys

- **GIVEN** a company entity with `title: Acme`, `legal_name: "Acme Solutions"`, `aliases: ["Acme Co", "AC"]`
- **WHEN** the vault is indexed
- **THEN** the node is resolvable by `Acme`, `Acme Solutions`, `Acme Co`, and `AC`

#### Scenario: Absent identity fields index cleanly

- **GIVEN** a note entity with only `id` and `title`
- **WHEN** the vault is indexed
- **THEN** the node carries no aliases and an empty `legal_name`
- **AND** it remains resolvable by `id` and `title` as before

