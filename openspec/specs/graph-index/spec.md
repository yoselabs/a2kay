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

The system SHALL store every graph edge with these fields: `origin` (one of `wikilink`, `frontmatter_ref`, `pending`; reserves `extracted`, `proposed` for v0.2+), `source_span` (file path + start_char + end_char), `confidence` (float 0..1 or null; null for explicit links), `source_node`, `target_node` (nullable when pending), `edge_kind` (e.g., `contains`, `references`, `of`, `attachment_of`).

#### Scenario: Wikilink edge populated

- **GIVEN** ADR-0001 body contains `[[a2kit]]` at char offset 1234..1241
- **WHEN** the vault is indexed
- **THEN** an edge exists with `source_node=adr:0001`, `target_node=a2kit`, `origin=wikilink`, `source_span={file: "…/0001.md", start_char: 1234, end_char: 1241}`, `confidence=null`

#### Scenario: Pending ref records target name

- **GIVEN** ADR-0001 body contains `[[Globex]]` and no entity with id `globex` exists
- **WHEN** the vault is indexed
- **THEN** an edge exists with `source_node=adr:0001`, `target_node=null`, `origin=pending`, `target_name_text="Globex"`

### Requirement: Backlinks query filterable by edge origin

The system SHALL, on `graph.backlinks(kind, id, origin?)`, return all incoming edges to the entity. The `origin` parameter filters by edge origin; absence returns all origins.

#### Scenario: Default backlinks include wikilinks and frontmatter refs

- **GIVEN** project P136 has 3 incoming wikilink edges and 5 incoming frontmatter refs
- **WHEN** `graph.backlinks(kind="project", id="P136")` is called
- **THEN** the response contains all 8 edges

#### Scenario: Filtered backlinks by origin

- **WHEN** `graph.backlinks(kind="project", id="P136", origin="frontmatter_ref")` is called in the same setup
- **THEN** the response contains exactly the 5 frontmatter ref edges

### Requirement: Broken refs returns enriched diagnosis

The system SHALL, on `graph.broken_refs(scope?)`, return a list of pending references. Each entry MUST include: `source_uri`, `link_text`, `position` (file + line + col), `reason` (one of `not_found`, `scope_denied`, `wrong_kind`), and `suggested_targets` (list of `{uri, score}` from fuzzy match).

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

The system SHALL maintain a `contained_in` / `contains` edge for every entity nested inside another entity's folder. For example, an ADR file under `Projects/P136/decisions/` has a `contained_in: P136` edge. Conversely, `graph.contains(kind, id)` lists the nested entities.

#### Scenario: Project lists its ADRs

- **GIVEN** 5 ADR files exist under `Projects/136-a2kay/decisions/`
- **WHEN** `graph.contains(kind="project", id="136")` is called
- **THEN** all 5 ADR entities are returned

### Requirement: Walk is bounded BFS, unique-node, 1-hop default

The system SHALL, on `graph.walk(start, steps?, edge_filter?)`, traverse outgoing and incoming edges from `start`, returning visited nodes and edges. Default `steps=1`. Cycles are handled by unique-node tracking (each node visited at most once). `edge_filter` accepts a list of `edge_kind` values to constrain traversal.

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

- **GIVEN** a kind registered with `file_pattern="Projects/{id}-{slug}/README.md"`
- **WHEN** the indexer classifies `Projects/140-agent-bootstrap-and-discovery/README.md`
- **THEN** it extracts `id="140"` and `slug="agent-bootstrap-and-discovery"`

#### Scenario: Single-token name still parses

- **GIVEN** the same kind
- **WHEN** the indexer classifies `Projects/136-a2kay/README.md`
- **THEN** it extracts `id="136"` and `slug="a2kay"`

### Requirement: Entity classification matches literal segments case-insensitively

The system SHALL match the literal segments of a `file_pattern` (e.g. a trailing `README.md`) case-insensitively when reverse-matching a path, so casing variants from externally-authored or imported vaults still classify as entities rather than orphans. The forward path resolution (`entity.create`) is unaffected and still writes the canonical casing declared in the pattern.

#### Scenario: Lowercase readme.md matches a README.md pattern

- **GIVEN** a kind registered with `file_pattern="People/{id}-{slug}/README.md"`
- **WHEN** the indexer classifies `People/114-gregg/readme.md`
- **THEN** the file is classified as that kind with `id="114"`, `slug="gregg"` (not reported as an orphan)

### Requirement: Kind resolution is deterministic when frontmatter does not decide

The system SHALL resolve an entity's kind by trusting the frontmatter `kind` first when its `file_pattern` matches the path. When frontmatter does not decide (absent, or its pattern does not match) and more than one registered `file_pattern` matches the path, the system SHALL select deterministically: the most specific pattern (greatest total literal-character length) wins, ties broken by lexicographically smallest kind name. Resolution MUST NOT depend on schema registration order.

#### Scenario: Most-specific pattern wins regardless of registration order

- **GIVEN** two kinds whose patterns both match a path, registered in either order
- **WHEN** the indexer classifies that path with no deciding frontmatter `kind`
- **THEN** the kind whose pattern has more literal (non-placeholder) characters is chosen, and the same path always resolves to the same kind across runs

### Requirement: Foldering resolution keys on composition cardinality

The system SHALL resolve a child entity's on-disk location so that a child whose composition maximum is 1 is placed as a flat file per its `file_pattern`, and a child whose composition maximum is greater than 1 is placed inside the grouping folder declared by its `file_pattern`. The grouping folder is not eagerly created; it materializes on disk when the first child of that kind is written (git does not track empty folders). Existing `{parent_path}` resolution is unchanged; this requirement fixes the interpretation of cardinality when resolving the target path.

#### Scenario: First card-n child materializes the grouping folder

- **GIVEN** `project` composition gives `adr` a maximum greater than 1 with `file_pattern="{parent_path}/decisions/{n:04}-{slug}.md"`
- **WHEN** the first `adr` is created under a project that has no `decisions/` folder yet
- **THEN** the adr file is written under `{parent_path}/decisions/` and the folder now exists

#### Scenario: card-1 child stays flat, no folder

- **GIVEN** `project` composition gives `timeline` a maximum of 1 with `file_pattern="{parent_path}/timeline.md"`
- **WHEN** a project's `timeline` is created
- **THEN** the timeline is written as `{parent_path}/timeline.md` with no per-kind folder introduced

