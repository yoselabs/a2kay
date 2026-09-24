# graph-index Specification

## Purpose
The derived graph over the vault, persisted as a DuckDB sidecar: nodes classified from their paths and frontmatter, edges extracted from declared relations and explicit wikilinks only, and statements reified into fileless nodes with deterministic identity. It answers the structural questions the file tree cannot — backlinks filtered by edge origin, bounded BFS walks, broken refs with an enriched diagnosis, containment, and queryable columns like projection status and aliases. Edges carry origin, source span, and confidence, so a caller can always tell what a link was inferred from.

## Requirements

### Requirement: Graph index persists as DuckDB sidecar

The system SHALL maintain a derived graph index in a DuckDB sidecar file at `$A2KIT_CONFIG_HOME/a2kay/<instance>/graph.duckdb`. The index is derived from vault frontmatter and body parse; it is fully rebuildable from files via `admin.reindex`. No graph data is canonical — files always are.

#### Scenario: Index rebuilt from vault

- **WHEN** the DuckDB sidecar is deleted and `admin.reindex()` is called
- **THEN** the graph index is rebuilt by scanning the vault
- **AND** subsequent `graph.backlinks` calls return the same results as before deletion

### Requirement: Edges carry origin, source_span, and confidence

The system SHALL store every graph edge with these fields: `origin` (one of `wikilink`, `frontmatter_ref`, `pending`; reserves `extracted`, `proposed` for v0.2+), `source_span` (file path + start_char + end_char), `confidence` (float 0..1 or null; null for explicit links), `source_node`, `target_node` (nullable when pending), `edge_type`.

`edge_type` names the **kind of claim**: a declared relation's name (`about`, `supported_by`, `attributed_to`, `references`), a structural relation (`contains`, `contained_in`, `of`, `attachment_of`, `has_statement`), or `mention` for a link written in the document body. `origin` and `authored` separately name **how the reference was spelled**, where `wikilink` means it was authored as `[[…]]`. The two axes are independent: a frontmatter relation authored as `[[…]]` has a relation name for `edge_type` and `wikilink` for `origin`. `wikilink` SHALL NOT be used as an `edge_type`.

#### Scenario: Wikilink edge populated

- **GIVEN** ADR-0001 body contains `[[a2kit]]` at char offset 1234..1241
- **WHEN** the vault is indexed
- **THEN** an edge exists with `source_node=adr:0001`, `target_node=a2kit`, `edge_type=mention`, `origin=wikilink`, `source_span={file: "…/0001.md", start_char: 1234, end_char: 1241}`, `confidence=null`

#### Scenario: Pending ref records target name

- **GIVEN** ADR-0001 body contains `[[Globex]]` and no entity with id `globex` exists
- **WHEN** the vault is indexed
- **THEN** an edge exists with `source_node=adr:0001`, `target_node=null`, `edge_type=mention`, `origin=pending`, `target_name_text="Globex"`

#### Scenario: A declared relation keeps its relation name even when spelled as a link

- **GIVEN** a statement whose `about` field is authored as `[[project/136]]`
- **WHEN** the vault is indexed
- **THEN** the edge has `edge_type=about` and `origin=wikilink`
- **AND** no edge for it has `edge_type=mention`

#### Scenario: Stored wikilink edge types are migrated

- **GIVEN** a graph database written before this change, holding edges with `edge_type='wikilink'`
- **WHEN** the store opens and runs its schema migration
- **THEN** every such row has `edge_type='mention'`
- **AND** running the migration a second time changes nothing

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

The system SHALL, on `graph.broken_refs(scope?)`, return a list of pending references **that were
authored as explicit `[[wikilinks]]`** (`authored="wikilink"`). A pending edge from a bare
declared-relation value (`authored="ref"`) SHALL NOT be reported as a broken ref — it is a
not-yet-created target that promotes on creation, not a broken link. A bare value in an undeclared
field is never an edge and therefore never appears. Each returned entry MUST include:
`source_uri`, `link_text`, `position` (file + line + col), `reason` (one of `not_found`,
`scope_denied`, `wrong_type`), and `suggested_targets` (list of `{uri, score}` from fuzzy match).

#### Scenario: Broken ref carries fuzzy suggestions

- **GIVEN** a body link `[[Globex Inc]]` exists; no entity with id `globex-inc` exists; an entity
  `companies/globex` exists
- **WHEN** `graph.broken_refs()` is called
- **THEN** the result contains an entry with `link_text="Globex Inc"`, `reason="not_found"`, and
  `suggested_targets` includes `{uri: "kay://entity/companies/globex", score: <0..1>}`

#### Scenario: A bare unresolved evidence string is not a broken ref

- **GIVEN** a statement whose `evidence` is the bare string `"quarterly report p.4"` (not a
  `[[wikilink]]`) and whose `attributed_to` is the bare name `"Robin Vale"`
- **WHEN** `graph.broken_refs()` is called
- **THEN** neither value appears in the result (they are statement properties, not edges)

#### Scenario: A bare unresolved declared-relation value is not a broken ref

- **GIVEN** a person with `employer: acme` and company `acme` does not exist
- **WHEN** `graph.broken_refs()` is called
- **THEN** the `employer` pending edge does not appear (it will promote when `acme` is created)

### Requirement: Validate vault returns grouped warnings

The system SHALL, on `graph.validate_vault(filter?)`, return a report grouping ValidationService warnings by entity. Each entry: `entity_uri`, `warnings: [{check, reason, severity, details}]`. The report MUST distinguish required-field, required-relation, broken-ref, type-coerce, and schema-drift checks.

#### Scenario: Vault report aggregates all warnings

- **GIVEN** 3 projects lack a `timeline` required relation
- **AND** 2 ADRs have a broken `[[link]]`
- **WHEN** `graph.validate_vault()` is called
- **THEN** the report lists 5 entities with 5 total warnings, correctly labeled by check type

### Requirement: contained_in and contains expose folder edges

The system SHALL maintain a `contained_in` / `contains` edge for every entity nested inside
another entity's folder. For example, an ADR file under `Projects/P136/decisions/` has a
`contained_in: P136` edge. Conversely, `graph.contains(type, id)` lists the nested entities and
by default rolls up **transitively** through nested containers (a `stage`, or a `register` under
a stage), so a top container reaches its grandchildren; a one-level (direct-children-only) mode
remains available for callers that need it. The transitive rollup is a bounded recursive descent
over the `contained_in` edge (containment depth is shallow — project → stage → register → item).

#### Scenario: Project lists its ADRs

- **GIVEN** 5 ADR files exist under `Projects/136-a2kay/decisions/`
- **WHEN** `graph.contains(type="project", id="136")` is called
- **THEN** all 5 ADR entities are returned

#### Scenario: containment rolls up through a stage

- **GIVEN** project P134 has a stage `02-poc-pitch` that directly contains 3 decisions
- **WHEN** `graph.contains(type="project", id="134")` is called with the default transitive rollup
- **THEN** the stage AND its 3 decisions are all returned
- **AND** the same query in one-level mode returns only the stage

### Requirement: Walk is bounded BFS, unique-node, 1-hop default

The system SHALL, on `graph.walk(start, steps?, edge_filter?)`, traverse outgoing and incoming edges from `start`, returning visited nodes and edges. Default `steps=1`. Cycles are handled by unique-node tracking (each node visited at most once). `edge_filter` accepts a list of `edge_type` values to constrain traversal.

#### Scenario: 1-hop walk returns immediate neighbors

- **GIVEN** project P136 has 3 outgoing wikilinks and 2 incoming backlinks
- **WHEN** `graph.walk(start="project:P136")` is called
- **THEN** the response contains 5 unique neighbor nodes and 5 edges

### Requirement: The graph reports mention clusters, and reserves no empty namespace

The system SHALL expose `graph.mention_clusters(min_sources)` on the CLI surface, returning
each `(source type, target type)` pair written in prose but never declared as a relation,
with both `coverage` (how much of the source type names a target) and `per_source` (how many
targets each one names). Neither is collapsed into a score: which of the two a cluster is —
a missing field, or ordinary prose — is a schema decision for a human.

The system SHALL NOT expose an endpoint that exists only to reserve a name. `graph.proposed_edges()`
did: it returned `[]` unconditionally behind a mounted CLI verb, so the one thing a caller could
learn from it was that it had nothing to say. A v0.2+ NER surface will be specified when it
computes something, and a name costs nothing to add then. Its removal is CLI-only — the verb was
never on the agent MCP surface.

#### Scenario: A pair written in prose but never declared

- **GIVEN** more than `min_sources` notes whose prose names a person, and no declared relation from `note` to `person`
- **WHEN** `graph.mention_clusters()` is called
- **THEN** the response carries a row for `(note, person)` with its `coverage` and `per_source`
- **AND** neither number is scored or thresholded into a recommendation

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

### Requirement: The node index carries generic properties for filtering

The system SHALL maintain a `node_prop(node_uri, key, value)` table and the indexer SHALL project into it every scalar or list-of-scalar frontmatter field of each node, excluding the structural fields already held as node columns (`id`, `type`, `title`, `path`) and the nested `statements` block. A list field SHALL produce one row per element, so a membership filter matches any element. The projection SHALL be rebuilt with its node on every upsert (replace-all), keeping it in lockstep with the frontmatter, and it is rebuildable from files, so an existing index gains the table and repopulates on reindex with no data migration. The system SHALL also expose a single-property write path so a derived value that is not an authored frontmatter field can be stored on a node.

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
- **THEN** `query(where={"country": "Turkey"})` returns it and `query(where={"country": "Kazakhstan"})` does not

### Requirement: Statements reify into fileless statement nodes

The graph indexer SHALL derive, for each entry in a subject entity's `statements`
frontmatter field, one `statement` node with `type="statement"`, `title` equal to the
statement's `content`, and `path=NULL` (marking it fileless). The statement node is
derived, never authored: no `file_pattern` is registered for it, and it is fully
re-derived on `admin.reindex`.

#### Scenario: A subject's statements each become a node

- **GIVEN** a company entity whose frontmatter carries two `statements`, with `content`
  "Robin's employer" and "Contract is $5,500/mo gross"
- **WHEN** the vault is indexed
- **THEN** two nodes exist with `type="statement"`, `title` equal to each `content`, and
  `path` null

#### Scenario: Statement nodes rebuild from files

- **GIVEN** a subject with one statement, already indexed
- **WHEN** the graph sidecar is deleted and `admin.reindex()` is called
- **THEN** the same statement node is present again with the same URI

### Requirement: Statement node identity is deterministic over (subject, content)

Each statement node's URI SHALL be a deterministic function of its subject entity's URI and
the statement's `content` string, so a re-projection over an unchanged subject produces the
identical URI (no orphan, no duplicate). Editing a statement's `content` SHALL yield a
different URI; two statements with identical `content` on the same subject SHALL collapse to
one node.

#### Scenario: Reindex is stable

- **GIVEN** a subject with a statement, indexed once
- **WHEN** the vault is indexed a second time with no change
- **THEN** the statement node's URI is unchanged and no duplicate statement node exists

#### Scenario: Editing content changes identity and sweeps the old node

- **GIVEN** a subject with a statement whose `content` is "employer since 2017"
- **WHEN** the `content` is edited to "employer since 2018" and the subject is re-indexed
- **THEN** a statement node for the new content exists and no statement node for the old
  content remains

### Requirement: Statement edges connect subject, object, and evidence

For each derived statement node the indexer SHALL emit a `has_statement` edge from the subject to
the statement node with `origin="derived"`. For the statement's `link`, `evidence`, and
`attributed_to` sub-fields, the indexer SHALL emit an edge **only when the sub-value is authored as
an explicit `[[wikilink]]`**: an `about` edge to the entity named by `link`; a `supported_by` edge
to each entity named in `evidence`; and an `attributed_to` edge to the entity named by
`attributed_to`. These sub-field → `edge_type` mappings are the fixed statement reification
contract (`link→about`, `evidence→supported_by`, `attributed_to→attributed_to`), declared in one
place rather than branched per field. A **bare** (non-wikilink) `evidence`, `attributed_to`, or
`link` value is a statement property, emits **no** edge, and is therefore never a broken ref. The
wikilink-authored edges resolve through the same pending-and-promote path as any reference: bound
when the target exists, else `origin="pending"`, `authored="wikilink"`, `target_name_text` set, so
a later-created target auto-binds. Absent `link` emits no `about` edge; empty `evidence` emits no
`supported_by` edge.

#### Scenario: A fully-linked statement emits all three edge kinds

- **GIVEN** a company statement with `content` "employer", `link` `[[Robin Vale]]`, and `evidence`
  `["[[acme-contract-scan]]"]`, where both targets already exist (and an `attributed_to`
  `[[morgan]]` likewise emits an `attributed_to` edge under the same rule)
- **WHEN** the vault is indexed
- **THEN** a `has_statement` edge runs subject→statement with `origin="derived"`
- **AND** an `about` edge runs statement→`Robin Vale`
- **AND** a `supported_by` edge runs statement→`acme-contract-scan`

#### Scenario: A statement with no link or evidence emits only the structural edge

- **GIVEN** a statement with `content` only, no `link`, no `evidence`, no `attributed_to`
- **WHEN** the vault is indexed
- **THEN** exactly one edge touches its statement node — the `has_statement` edge from the
  subject — and no `about`, `supported_by`, or `attributed_to` edge exists

#### Scenario: Bare provenance emits no edge

- **GIVEN** a statement with `content` "employer", `attributed_to` the bare name `"Robin Vale"`,
  and `evidence` the bare string `"contract, on file"` (neither authored as a `[[wikilink]]`)
- **WHEN** the vault is indexed
- **THEN** exactly one edge touches the statement node — the `has_statement` edge — and no
  `about`, `supported_by`, or `attributed_to` edge exists
- **AND** the bare `attributed_to` and `evidence` remain readable as statement properties

#### Scenario: Missing evidence target is recorded as pending and later promotes

- **GIVEN** a statement whose `evidence` names `[[future-invoice]]`, which does not yet exist
- **WHEN** the vault is indexed
- **THEN** a `supported_by` edge exists with `origin="pending"`, `authored="wikilink"`,
  `target_name_text="future-invoice"`
- **AND WHEN** an entity resolving to `future-invoice` is later created and links are resolved
- **THEN** that `supported_by` edge binds to it with a non-null `target_uri`

### Requirement: Derived statement nodes are owner-scoped cleaned on re-index

The `node` table SHALL carry a nullable `derived_from` column holding the subject URI a
derived node was projected from (`NULL` for file-backed nodes), added by a guarded in-place
schema migration (a `SCHEMA_VERSION` bump) so an existing index upgrades without a full
rebuild. When a subject is re-indexed, the indexer SHALL delete every node with
`derived_from` equal to that subject's URI, together with those nodes' outgoing edges,
before re-deriving its statements — so removing or editing a statement leaves no orphan node
or edge on a live index.

#### Scenario: Existing index migrates in place

- **GIVEN** a graph index created before this change (no `derived_from` column)
- **WHEN** the store opens at the new schema version
- **THEN** the `derived_from` column is added in place (existing rows null) without a full
  rebuild

#### Scenario: Removing a statement removes its node and edges

- **GIVEN** a subject with two statements, indexed
- **WHEN** one statement is deleted from the frontmatter and the subject is re-indexed
- **THEN** only one statement node remains for that subject
- **AND** the removed statement's `about`/`supported_by` edges no longer exist

### Requirement: Derived nodes are never link-resolution targets

Link resolution SHALL exclude nodes whose `derived_from` is non-null, so a statement node
whose `title` (its `content`) coincides with a `[[wikilink]]` text can never satisfy that
link. File-backed nodes resolve exactly as before.

#### Scenario: A statement whose content matches a link text is not resolved

- **GIVEN** a statement node whose `content` is "Acme" and a separate file-backed
  company entity whose `title` is "Acme"
- **WHEN** a `[[Acme]]` reference is resolved
- **THEN** it resolves to the file-backed company, never to the statement node

### Requirement: Node index canonicalizes evidence strength

The graph indexer SHALL resolve, for every entity node, an effective evidence
strength and store it as the node's `strength` property (on the generic `node_prop`
store). Resolution order: an authored `strength` frontmatter field whose value is a
known tier (`corroborated` or `documented`) wins; otherwise the entity's kind
`default_strength` if the kind declares one; otherwise the node has no effective
`strength`. A kind default therefore surfaces as a queryable `strength` property even
though it was never authored. A re-index recomputes it from the current frontmatter
and ontology.

#### Scenario: A kind default supplies a queryable strength

- **GIVEN** an `artifact` kind that declares `default_strength: documented` and an
  artifact entity with no authored `strength`
- **WHEN** the vault is indexed
- **THEN** `query(where={"strength": "documented"})` returns that artifact

#### Scenario: An authored strength overrides the kind default

- **GIVEN** an `artifact` entity whose frontmatter authors `strength: corroborated`
- **WHEN** the vault is indexed
- **THEN** `query(where={"strength": "corroborated"})` returns it and
  `query(where={"strength": "documented"})` does not

### Requirement: Statement basis is derived from resolved evidence strength

For each reified statement node the indexer SHALL derive a `basis` and store it as the
statement node's `basis` property. `basis` is the strongest tier among the strengths of
the nodes its `supported_by` edges resolve to, over the ordered scale
`asserted < corroborated < documented`. A statement with no resolved evidence (no
`supported_by` edge, all evidence pending, or every resolved evidence node having no
effective strength) SHALL have `basis` equal to `asserted`. Because `basis` is
recomputed whenever the subject is re-indexed, evidence that resolves on a later index
upgrades the statement's basis with no separate mechanism. Only statement nodes carry a
`basis` property.

#### Scenario: Documented evidence yields a documented basis

- **GIVEN** a statement whose `evidence` names an existing artifact node with
  effective strength `documented`
- **WHEN** the vault is indexed
- **THEN** the statement node's `basis` property is `documented`

#### Scenario: The strongest evidence wins

- **GIVEN** a statement with two resolved evidence nodes, one `corroborated` and
  one `documented`
- **WHEN** the vault is indexed
- **THEN** the statement node's `basis` property is `documented`

#### Scenario: No resolved evidence floors basis at asserted

- **GIVEN** a statement with no `evidence`, or whose only `evidence` target is still
  pending
- **WHEN** the vault is indexed
- **THEN** the statement node's `basis` property is `asserted`

#### Scenario: Basis upgrades when evidence resolves on a later index

- **GIVEN** a statement whose `evidence` names a `documented` artifact that does not
  yet exist, indexed once with `basis` `asserted`
- **WHEN** that artifact entity is created and the vault is re-indexed
- **THEN** the statement node's `basis` property is `documented`

### Requirement: Edges are extracted from declared relations and explicit wikilinks only

The indexer SHALL emit a graph edge for a frontmatter field value in exactly two cases, and no
other:

1. **Explicit wikilink** — the value (or any element of a list value) is authored as `[[…]]`. The
   edge's `edge_type` is the field's declared relation name when the field matches one of the
   kind's declared relations (`allowed_relations`/`required_relations`), otherwise `references`.
2. **Declared-relation bare value** — the field name matches a declared relation of the entity's
   kind and the value is a bare id/name string. The edge's `edge_type` is that relation name.

A bare scalar or list value in a field that is **neither** a declared relation **nor** an explicit
wikilink SHALL NOT become an edge; it is projected as a `node_prop` only. The prior
"every field becomes a `frontmatter_ref`" behavior and its `{id, type, title, tags, statements}`
edge skip-set are removed. `contained_in` (derived from the `parent_path` path-capture) and body
`[[wikilinks]]` are unaffected.

#### Scenario: A declared relation authored bare becomes a typed edge

- **GIVEN** a `person` kind declaring a relation `employer` (type `company`) and a person entity
  whose frontmatter has `employer: acme` where company `acme` exists
- **WHEN** the vault is indexed
- **THEN** an edge exists with `edge_type="employer"`, `source_node=<person>`,
  `target_node=<acme>`, `origin="frontmatter_ref"`

#### Scenario: An undeclared bare value is a property, not an edge

- **GIVEN** an entity whose frontmatter has `mood: cautious` and no kind relation named `mood`,
  and the value is not a `[[wikilink]]`
- **WHEN** the vault is indexed
- **THEN** no edge is emitted for `mood`
- **AND** `query(where={"mood": "cautious"})` returns the entity (it is a `node_prop`)

#### Scenario: An explicit wikilink in an undeclared field still becomes an edge

- **GIVEN** an entity with `see_also: "[[research/152]]"` where `see_also` is not a declared
  relation and `research/152` exists
- **WHEN** the vault is indexed
- **THEN** an edge exists with `edge_type="references"`, resolved to `research/152`,
  `origin="wikilink"`

### Requirement: Pending edges record wikilink-vs-bare authorship

The `edge` table SHALL carry a nullable `authored` marker (`wikilink` | `ref`) recording whether
an edge's source text was an explicit `[[wikilink]]` or a bare declared-relation value. The marker
SHALL be set when the edge is created and SHALL survive the pending→bound promotion. The column
SHALL be added by a guarded in-place schema migration (a `SCHEMA_VERSION` bump), so an existing
index upgrades without a full rebuild; on upgrade, existing `pending` rows default to `wikilink`
(preserving current genuine broken refs) and are corrected on the next full reindex.

#### Scenario: A bare declared-relation pending edge is marked ref

- **GIVEN** a person with `employer: acme` and company `acme` does not yet exist
- **WHEN** the vault is indexed
- **THEN** a pending edge exists with `edge_type="employer"`, `origin="pending"`,
  `authored="ref"`, `target_name_text="acme"`
- **AND WHEN** company `acme` is later created and links are resolved
- **THEN** the edge binds with a non-null `target_node` (promote-on-create is preserved)

#### Scenario: A wikilink pending edge is marked wikilink

- **GIVEN** a body or field value `[[Globex]]` with no entity `globex`
- **WHEN** the vault is indexed
- **THEN** the pending edge has `authored="wikilink"`

### Requirement: The shared vault walk excludes a top-level `Archive/` folder

The single vault walk that both the graph indexer and the search indexer consume (`iter_indexable`
/ `_iter_md_files`) SHALL exclude any Markdown file whose vault-relative path begins with a
top-level `Archive/` segment, in addition to its existing exclusions (dot-directories and
`*.distilled.md` overlays). Because graph and search build from this one walk, both inherit the
exclusion. The exclusion keys on the first path segment only, so a folder named `archive` nested
deeper in the tree is still indexed.

#### Scenario: Archive files never become graph nodes

- **GIVEN** a file at `Archive/legacy/plan.md` and a normal entity at `Projects/136-a2kay/README.md`
- **WHEN** the graph index is (re)built
- **THEN** the project is a node and the `Archive/` file is not
- **AND** the same walk yields no `Archive/` path to the search indexer

#### Scenario: A deep archive-named folder is not excluded

- **GIVEN** a file at `Researches/159/archive/appendix.md`
- **WHEN** the vault is walked for indexing
- **THEN** the file is included (only a vault-root `Archive/` is skipped)

### Requirement: Mention clusters surface relations the schema has no field for

The system SHALL, on `graph.mention_clusters(min_sources?)`, return body-mention edges grouped by `(source type, target type)`, excluding any pair of entities that already has a typed edge between them. `contained_in` and `has_statement` do not count as typed for this purpose: both are structural projections, not a relation an author declared.

Each row SHALL carry `source_type`, `target_type`, `sources` (distinct mentioning entities), `of_type` (entities of the source type in the vault), `coverage` (`sources / of_type`), `mentions`, and `per_source` (`mentions / sources`). Rows with fewer than `min_sources` distinct sources (default 5) SHALL be omitted. Rows SHALL be ordered by `coverage` descending, then `per_source` ascending.

The two ratios are reported separately and SHALL NOT be combined into a single score: a missing field shows as high coverage with `per_source` near 1 (most entities of the type name exactly one target), while ordinary prose cross-referencing shows as many targets per source. Which of the two a cluster is remains a human judgement, and this verb informs it rather than making it.

#### Scenario: A one-to-one relation written in prose is surfaced

- **GIVEN** 10 `register_item` entities exist and 6 of them each mention exactly one `person` in their body
- **AND** no `register_item` declares a relation to a `person`
- **WHEN** `graph.mention_clusters(min_sources=5)` is called
- **THEN** a row exists with `source_type=register_item`, `target_type=person`, `sources=6`, `of_type=10`, `coverage=0.6`, `per_source=1.0`

#### Scenario: An already-modelled pair is not reported

- **GIVEN** a note whose body mentions `[[project/136]]` and whose frontmatter also declares `about: [[project/136]]`
- **WHEN** `graph.mention_clusters` is called
- **THEN** that mention does not contribute to any row

#### Scenario: Containment does not count as already-modelled

- **GIVEN** a child entity whose body mentions its own parent, with no declared relation between them
- **WHEN** `graph.mention_clusters` is called
- **THEN** that mention still contributes, because `contained_in` is derived from the path rather than authored

#### Scenario: The long tail is suppressed

- **GIVEN** a `(source type, target type)` pair with 2 distinct mentioning entities
- **WHEN** `graph.mention_clusters(min_sources=5)` is called
- **THEN** no row for that pair is returned

#### Scenario: An unresolved mention has no target type and is excluded

- **GIVEN** a body mention of a name that resolves to no entity, stored with `origin='pending'`
- **WHEN** `graph.mention_clusters` is called
- **THEN** it contributes to no row
