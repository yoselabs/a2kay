# graph-index Specification

## Purpose
The derived graph over the vault, persisted as a SQLite sidecar: nodes classified from their paths and frontmatter, edges extracted from declared relations and explicit wikilinks only, and statements reified into fileless nodes with deterministic identity. It answers the structural questions the file tree cannot — backlinks filtered by edge origin, bounded BFS walks, broken refs with an enriched diagnosis, containment, and queryable columns like projection status and aliases. Edges carry origin, source span, and confidence, so a caller can always tell what a link was inferred from.

## Requirements

### Requirement: Graph index persists as DuckDB sidecar

The system SHALL maintain a derived graph index in a SQLite sidecar file (WAL mode) at `$A2KAY_CONFIG_HOME/a2kay/<instance>/graph.sqlite`. The index is derived from vault frontmatter and body parse; it is fully rebuildable from files via `admin.reindex`. No graph data is canonical — files always are. Typed values are stored so that their order is kept: a number as `REAL`, a time as fixed-width ISO 8601 text in UTC, and a time read back from the store is a `datetime` again.

#### Scenario: Index rebuilt from vault

- **WHEN** the SQLite sidecar is deleted and `admin.reindex()` is called
- **THEN** the graph index is rebuilt by scanning the vault
- **AND** subsequent `graph.backlinks` calls return the same results as before deletion

#### Scenario: A time sort reads back a datetime

- **GIVEN** tasks with `due` 2026-07-01 and 2026-07-15
- **WHEN** a page is sorted by `due`
- **THEN** each row's sort value is a `datetime`, in time order

### Requirement: Edges carry origin, source_span, and confidence

The system SHALL store every graph edge as one reference as written, with: `source_uri`,
`edge_type`, `key` (what it names, in the form resolution compares it), `text` (as written),
`origin` (one of `wikilink`, `frontmatter_ref`, `contained_in`, `derived`), `target_uri`
(empty while the reference waits for a target), and `source_span`. `origin` SHALL be set when
the edge is made and never change; binding and unbinding change only `target_uri`. The system
SHALL NOT store a confidence.

`edge_type` names the **kind of claim**: a declared field or relation name, `contained_in` for
folder nesting, `references` for a `[[…]]` in an undeclared field, or `mention` for a link
written in the document body. `origin` separately names **how the edge was made**. `wikilink`
SHALL NOT be used as an `edge_type`.

#### Scenario: Wikilink edge populated

- **GIVEN** a note's body contains `[[a2kit]]` and entity `a2kit` exists
- **WHEN** the vault is indexed
- **THEN** an edge exists with `edge_type=mention`, `origin=wikilink`, `text="a2kit"` and a target

#### Scenario: Pending ref records target name

- **GIVEN** a note's body contains `[[Globex]]` and nothing is named Globex
- **WHEN** the vault is indexed
- **THEN** an edge exists with `edge_type=mention`, `origin=wikilink`, `text="Globex"` and no target

#### Scenario: A declared relation keeps its relation name even when spelled as a link

- **GIVEN** an entity whose declared `employer` field is written `[[acme]]`
- **WHEN** the vault is indexed
- **THEN** the edge has `edge_type=employer` and `origin=wikilink`
- **AND** no edge for it has `edge_type=mention`

#### Scenario: Stored wikilink edge types are migrated

- **GIVEN** a graph database written in an earlier edge shape (with `edge_type='wikilink'` rows,
  `authored`, `confidence` or `target_name_text`)
- **WHEN** the store opens and runs its schema migration
- **THEN** the edge table is recreated in the current shape and every node is re-derived on the
  next indexing pass, so no `wikilink` edge type survives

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

The system SHALL, on `graph.broken_refs(scope?)`, return the references still waiting for a target
**that were written as explicit `[[wikilinks]]`** (`origin="wikilink"`). A waiting bare name in a
declared field (`origin="frontmatter_ref"`) SHALL NOT be reported — it binds when its target is
created. Each returned entry MUST include: `source_uri`, `link_text`, `position` (file + line +
col), `reason` (one of `not_found`, `scope_denied`, `wrong_type`), and `suggested_targets` (list of
`{uri, score}` from fuzzy match).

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
- **THEN** neither value appears in the result (both wait as `frontmatter_ref`)

#### Scenario: A bare unresolved declared-relation value is not a broken ref

- **GIVEN** a person with `employer: acme` and company `acme` does not exist
- **WHEN** `graph.broken_refs()` is called
- **THEN** the `employer` edge does not appear (it binds when `acme` is created)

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

The system SHALL derive a node's identity by preferring the **`{id}` captured from the file path** (the folder/name) over the frontmatter `id`. The precedence order is: the `{id}` path capture, then the frontmatter `id`, then the `{slug}` capture, then the file stem. The chosen source is **canonicalized** — an all-digit id keys on its unpadded integer form (`085` → `85`) — so a padded folder and a bare-integer frontmatter id are one identity. The folder is the authoritative, human-navigated source of truth; a frontmatter `id` beside it is a second copy that validation reports (ADR 0036). A type whose `file_pattern` captures no `{id}` (keyed by slug/path only) falls through to the frontmatter id, then the slug.

#### Scenario: Folder id wins over a disagreeing frontmatter id

- **GIVEN** a node at `Projects/052-x/README.md` with frontmatter `id: 42`
- **WHEN** it is classified
- **THEN** its identity is `52` (the canonical folder id), not `42` (the frontmatter id)
- **AND** the disagreement is surfaced as an `id_written_twice` finding (per validation-service)

#### Scenario: Numeric identity ignores zero-padding

- **GIVEN** a node in folder `Projects/085-x` with frontmatter `id: 85`
- **WHEN** it is classified
- **THEN** its identity is the canonical `85` (the padded folder and the bare-integer frontmatter id are the same node)

#### Scenario: Slug rename keeps identity; only renumber changes it

- **GIVEN** a node at `Projects/085-a2kay/README.md` with identity `85`
- **WHEN** the folder is renamed out-of-band to `Projects/085-a2kay-engine/` (slug only, `{id}` unchanged) and the vault is reindexed
- **THEN** the node still has id `85` (the `{id}` capture is unchanged, so id-anchored links stay valid)

#### Scenario: Frontmatter id used when the pattern captures no path id

- **GIVEN** a type whose `file_pattern` captures no `{id}` but whose file has a frontmatter `id`
- **WHEN** it is classified
- **THEN** its id is taken from the frontmatter id (then slug), canonicalized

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

### Requirement: Edges are extracted from declared relations and explicit wikilinks only

The indexer SHALL emit a graph edge for a frontmatter field value in exactly three cases, and no
other:

1. **Declared link field** — the field is declared with a link type. The edge's `edge_type` is
   the field name (see "Link fields become edges named after the field").
2. **Explicit wikilink** — the value (or any element of a list value) is authored as `[[…]]`. The
   edge's `edge_type` is the field's declared relation name when the field matches one of the
   kind's declared link relations, otherwise `references`.
3. **Declared-relation bare value** — the field name matches a declared link relation of the
   entity's kind and the value is a bare id/name string. The edge's `edge_type` is that relation
   name.

A child relation (its target kind is placed inside the parent's folder) is never read from a
frontmatter key: the child is the file in the parent's folder, and `contained_in` is its edge. A
bare scalar or list value in a field that is none of these SHALL NOT become an edge; it is
projected as a `node_prop` only. `contained_in` (derived from the `parent_path` path-capture) and
body `[[wikilinks]]` are unaffected.

#### Scenario: A declared relation authored bare becomes a typed edge

- **GIVEN** a `person` kind declaring a relation `employer` (type `company`) and a person entity
  whose frontmatter has `employer: acme` where company `acme` exists
- **WHEN** the vault is indexed
- **THEN** an edge exists with `edge_type="employer"`, `source_node=<person>`,
  `target_node=<acme>`, `origin="frontmatter_ref"`

#### Scenario: A key named after a child relation is not that relation

- **GIVEN** a project with `timeline: "[[timeline/x]]"` in its frontmatter
- **WHEN** the vault is indexed
- **THEN** no edge with `edge_type="timeline"` is emitted from the project

#### Scenario: An undeclared bare value is a property, not an edge

- **GIVEN** an entity whose frontmatter has `mood: cautious` and no kind relation or link field
  named `mood`, and the value is not a `[[wikilink]]`
- **WHEN** the vault is indexed
- **THEN** no edge is emitted for `mood`
- **AND** `query(where={"mood": "cautious"})` returns the entity (it is a `node_prop`)

#### Scenario: An explicit wikilink in an undeclared field still becomes an edge

- **GIVEN** an entity with `see_also: "[[research/152]]"` where `see_also` is not declared and
  `research/152` exists
- **WHEN** the vault is indexed
- **THEN** an edge exists with `edge_type="references"`, resolved to `research/152`,
  `origin="wikilink"`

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

### Requirement: Graph storage holds graph primitives; features own their queries

The graph store SHALL expose nodes, edges, properties, reference resolution and
containment, and SHALL import no feature module. A feature that keeps SQL over the graph's
tables (evidence verification, schema suggestions) SHALL own that SQL in its own module,
over the shared connection, and SHALL return typed results rather than rows keyed by SQL
aliases. A caller that only reads SHALL depend on a read-only interface to the store.

#### Scenario: A renamed SQL alias fails where the SQL lives

- **GIVEN** the mention-cluster query
- **WHEN** one of its column aliases is renamed
- **THEN** the schema-suggestions module's own tests fail, not the wire

### Requirement: Inline items become owned nodes

For each item of a `list[<inline kind>]` or `set[<inline kind>]` field, the graph indexer SHALL derive one node with
`type` equal to the inline kind, `title` equal to the item's `key` value, `path` null, and
`derived_from` equal to the owning entity. The item's scalar fields SHALL be its properties. An
item with no non-empty `key` value SHALL be skipped. The node is derived, never authored, and is
fully re-derived on `admin.reindex`.

#### Scenario: A person's statements each become a node

- **GIVEN** a person whose `statements` holds two items with `content` "Robin works at Acme" and
  "Robin speaks Turkish"
- **WHEN** the vault is indexed
- **THEN** two nodes exist with `type="statement"`, `title` equal to each `content`, `path` null

### Requirement: Inline item identity is its id, else its key

An inline item's node uri SHALL be a deterministic function of its owner's uri and the item's
`id` when the item authors one, else its `key` value. Re-indexing an unchanged owner SHALL yield
the same uri; editing the key of an item without `id` SHALL yield a new uri; editing the key of
an item with `id` SHALL NOT. Items with the same identity on one owner SHALL collapse to one node.

#### Scenario: An authored id survives a reword

- **GIVEN** a statement with `id: s-turkish` and `content` "Robin speaks Turkish"
- **WHEN** its content is edited to "Robin speaks fluent Turkish" and the owner re-indexed
- **THEN** the statement node's uri is unchanged

#### Scenario: Without an id, a reword is a new claim

- **GIVEN** a statement without `id`, content "employer since 2017"
- **WHEN** its content is edited to "employer since 2018" and the owner re-indexed
- **THEN** a node for the new content exists and none for the old

### Requirement: Link fields become edges named after the field

For each declared link field of an entity — or of an inline item — the indexer SHALL emit one edge
per link value, from the entity (or item node) to the target, with `edge_type` equal to the field
name. The indexer SHALL take each value as the link the file store parsed, never by re-reading
wikilink text. The edge's key SHALL be the link's `type/id` anchor when it has one, else its text,
in the form resolution compares. A value stored `[[…]]` SHALL carry `origin="wikilink"`; a bare
value found in an old file SHALL carry `origin="frontmatter_ref"`. Both resolve through the
waiting-and-bind path. For each inline-kind field the indexer SHALL emit an edge from the owner to
each item node with `edge_type` equal to the field name and `origin="derived"`.

#### Scenario: A claim's links are edges named after its fields

- **GIVEN** a person statement with `link: "[[company/85|Acme]]"`, `evidence: ["[[source/7|Acme contract]]"]`,
  `attributed_to: "[[person/12|Sam Okoro]]"`, all existing
- **WHEN** the vault is indexed
- **THEN** a `statements` edge runs person → statement with `origin="derived"`
- **AND** `link`, `evidence` and `attributed_to` edges run from the statement to each target

#### Scenario: An anchored field link and its old name-only spelling are keyed apart

- **GIVEN** a person with `employer: ["[[company/85|Acme]]"]` and a second person with `employer: ["[[Acme]]"]`
- **WHEN** the vault is indexed
- **THEN** the first edge's key is `company/85` and the second's is `Acme`
- **AND** both bind to company 85 while it is the only company titled Acme

#### Scenario: A missing evidence target binds later

- **GIVEN** a statement whose `evidence` is stored `[[Future invoice]]`, which does not exist
- **WHEN** the vault is indexed
- **THEN** an `evidence` edge waits with text `Future invoice`
- **AND WHEN** a source titled `Future invoice` is created and links are resolved
- **THEN** the edge binds

#### Scenario: A bare value in an old file is a frontmatter reference

- **GIVEN** an old person file with `employer: ["Acme"]` and one company Acme
- **WHEN** the vault is indexed
- **THEN** an `employer` edge with `origin="frontmatter_ref"` is bound to Acme

### Requirement: Field defaults are node properties

For a field that declares a `default`, the indexer SHALL record the default as the node's
property of that name when the entity leaves the field out. An authored value SHALL win.

#### Scenario: A kind default is queryable

- **GIVEN** `artifact.strength` with `default: documented` and an artifact without `strength`
- **WHEN** the vault is indexed
- **THEN** `query(where={"strength": "documented"})` returns it

### Requirement: The graph stores no basis

The indexer SHALL NOT compute or store a `basis` property. How well a claim is backed is
worked out by its reader from the `strength` of each entity its `evidence` edges reach.

#### Scenario: A statement node has no basis

- **GIVEN** a statement with documented evidence
- **WHEN** the vault is indexed
- **THEN** the statement node has no `basis` property

### Requirement: Upgrading the graph re-derives every entity once

A graph file written under another schema version SHALL be emptied when the store opens and
re-derived from the vault by the next index pass, so nothing stored under an old shape survives
an upgrade. There is no in-place migration of graph data.

#### Scenario: Old edge names are gone after upgrade

- **GIVEN** a graph file holding `has_statement` and `supported_by` edges under an older schema version
- **WHEN** the store opens at the current schema version and the vault is indexed incrementally
- **THEN** no `has_statement` or `supported_by` edge remains

#### Scenario: Another schema version is rebuilt

- **GIVEN** a graph file whose schema version is not the current one
- **WHEN** a2kay starts
- **THEN** every entity of the vault is in the graph and the schema version is the current one

### Requirement: What a reference binds to follows the graph as it is now

A written reference SHALL be bound exactly when its key has one match among the kinds its
field accepts, in the graph as it is now. When a node is created, deleted, or changes what it
answers to (its `type/id`, id, title, aliases or legal name), every reference bound to it or
naming one of its old or new keys SHALL be re-evaluated in the same indexing pass. No edge SHALL
name a node that does not exist. Incremental indexing SHALL produce the same edges as a full
rebuild.

#### Scenario: Deleting a target makes its links wait

- **GIVEN** a note whose body says `[[Acme]]`, bound to company Acme
- **WHEN** Acme's file is deleted and the change is indexed
- **THEN** the mention waits with no target, as a rebuild would leave it

#### Scenario: A namesake makes a bound link ambiguous

- **GIVEN** a note whose `[[Acme]]` is bound to company Acme
- **WHEN** a person titled Acme is created
- **THEN** the mention waits with no target, as a rebuild would leave it

#### Scenario: An alias binds and unbinds with its entity

- **GIVEN** a note whose `[[Acme Co]]` waits
- **WHEN** company Acme gains the alias `Acme Co`, and later loses it
- **THEN** the mention binds to Acme, and later waits again

### Requirement: A link field binds only among the kinds it accepts

A reference in a field declared `link[<kind>]` (or a relation naming a type) SHALL resolve only
among entities of that kind. A body mention, an undeclared field and `link[any]` SHALL resolve
among every kind.

#### Scenario: Same name, two fields, two targets

- **GIVEN** a company and a person both titled Acme, and a note with `employer: ["[[Acme]]"]`
  (`link[company]`) and `manager: "[[Acme]]"` (`link[person]`)
- **WHEN** the vault is indexed
- **THEN** `employer` binds the company and `manager` binds the person
- **AND** a body `[[Acme]]` waits, ambiguous

### Requirement: A linked pair is reported once

The edge store SHALL keep one row per `(source, edge_type, key)`: the same name written twice is
one row, and two spellings of one target (`[[Acme]]`, `[[Acme Co]]`) are two rows.
`graph.backlinks`, `graph.walk` and node queries SHALL report a linked pair once.

#### Scenario: Two spellings, one backlink

- **GIVEN** a note that writes `[[Acme]]`, `[[Acme Co]]` (an alias) and `[[Acme]]` again
- **WHEN** Acme's backlinks are listed
- **THEN** the note appears once

### Requirement: A derived store with drifted indexes is rebuilt from the vault

When the graph store or the search store raises a SQLite corruption error (a corrupt database or a file that is not a database; never a busy or locked error), a2kay SHALL NOT try to repair the file. On start, a graph or search file that SQLite cannot read SHALL be set aside (`<file>.corrupt-<stamp>`, with its `-wal` and `-shm`) and opened empty, and corruption hit while indexing the graph SHALL set the graph file aside and index the whole vault into a fresh one. While serving, corruption SHALL mark the store for rebuild and fail the call with `DerivedStoreDamagedError`; the next start SHALL set a marked store aside before opening it. An integrity check of a SQLite file SHALL run on a fresh connection, never on a long-lived one.

#### Scenario: Drift on start heals
- **GIVEN** a graph store whose indexing raises a SQLite corruption error
- **WHEN** a2kay starts
- **THEN** the old file is kept as `graph.sqlite.corrupt-<stamp>` and every entity is readable from the rebuilt store

#### Scenario: Drift while serving asks for a restart
- **WHEN** a graph index update raises a SQLite corruption error
- **THEN** the call fails with `DerivedStoreDamagedError`, and the next start rebuilds that store

#### Scenario: A corrupt search file while serving asks for a restart
- **WHEN** a search index update raises a SQLite corruption error
- **THEN** the call fails with `DerivedStoreDamagedError` and the search file is marked for rebuild

#### Scenario: A locked search file is not damage
- **WHEN** a search index update raises `database is locked`
- **THEN** the error propagates as it is and the search file is not marked

#### Scenario: A corrupt search file on start is set aside
- **GIVEN** a `search.sqlite` that is not a database
- **WHEN** a2kay starts
- **THEN** the file is kept as `search.sqlite.corrupt-<stamp>` and a fresh index is opened cold

#### Scenario: A graph file that is not a database is set aside on start
- **GIVEN** a `graph.sqlite` that is not a database
- **WHEN** a2kay starts
- **THEN** the file is kept as `graph.sqlite.corrupt-<stamp>` and every entity is readable from the rebuilt store

### Requirement: A whole-vault index drops the nodes of files that are gone

An index walk over the whole vault SHALL delete every node that has a file path and was not met by the walk — its file deleted, unreadable, or now answering to another address — together with its outgoing edges and derived nodes, and every derived (inline-item) node whose owner is gone or whose owner's kind no longer declares inline items, before links are bound. A link to such a node SHALL then be pending and reported as a broken ref. A walk scoped to named paths SHALL NOT delete nodes it did not name.

#### Scenario: A deleted entity's link shows broken after reindex
- **GIVEN** entity B linking `[[research/alpha]]`, and research `alpha`'s file deleted outside a2kay
- **WHEN** `admin reindex` runs
- **THEN** the graph holds no node for `research/alpha` and `graph doctor` reports B's link as broken

#### Scenario: Items a kind stopped declaring are dropped
- **GIVEN** a derived `statement` node owned by a research, and research declares no inline items
- **WHEN** `admin reindex` runs
- **THEN** the graph holds no node for that statement

#### Scenario: Live nodes survive
- **GIVEN** a vault whose files are all present
- **WHEN** `admin reindex` runs
- **THEN** the graph holds the same nodes as before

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

### Requirement: Structured query folds the read verbs and refuses what the ontology rules out

The system SHALL provide a `query({text?, type?, parent?, backlinks_of?, outgoing_of?, edge?, where?, order?, facet?, limit?, cursor?, transitive?})` operation — the MCP tool `find`, the CLI `a2kay graph query`, the spoke `graph_query` — that compiles to parameterized SQL over the node/edge/node_prop tables and returns a page of entity rows with `next_cursor` and `total`, the number of entities that match whatever `limit` keeps. A row SHALL be `{ref, type, id, title}`, plus `when` and `when_source` as "Every node has a domain time" says, `summary` as "A row carries its kind's summary" says, and, when `text` is given, `match`, `hits`, `passages` and `related` (vault-search). `text` SHALL be a string or a list of strings — phrasings of one question, the first being the question itself; no path and no URI. A row for an inline item SHALL carry `derived_from`, the ref of the entity that holds it. It SHALL fold the read verbs: `type` (one kind or a list) filters by kind (as `list_`), `parent` returns the children nested in that entity (as `contains`, transitively unless `transitive=False`), `backlinks_of` returns the source entities of edges into that entity (as `backlinks`), and `outgoing_of` returns the target entities of edges from that entity (as `contained_in`/`outgoing`). `edge` narrows `backlinks_of` and `outgoing_of` to edges of that type (a link field's name, `mention`, or `contained_in`), so every owner of an entity is `find(backlinks_of=…, edge="owner")`; an `edge` the ontology does not know for the kinds in scope SHALL be an `invalid_filter` finding with check `undeclared_edge` and `allowed` the known edge types, and an `edge` with neither `backlinks_of` nor `outgoing_of` SHALL fail `invalid_argument` (`details.argument == "edge"`). `parent`, `backlinks_of` and `outgoing_of` SHALL take a ref or a name (mcp-surface). `find` is the sole MCP read-path for these folds and for text search; `list_`, `backlinks`, `contains`, `contained_in`, `outgoing` and `search` remain off the MCP surface.

A `where` key SHALL name a field of the kinds in `type` (or, without `type`, of any registered kind, inline kinds included), a structural node column (`type`, `id`, `title`, `projection_status`), `created`, `updated`, or `when`; it MAY carry an operator suffix: `=` (none), `!=`, `>=`, `>`, `<=`, `<`. `path` SHALL NOT be a structural key. Comparison SHALL follow the field's declared type: a `datetime` field, `created`, `updated` and `when` compare as time spans, where a partial date is its whole span (`"2026-07"` is July), equality is overlap, `>=` and `<` compare span starts, `>` means after the whole span and `<=` means starting before it ends; an `int` field compares as a number; an ordered enum compares by rank; any other field compares as text, where only `=` and `!=` apply. A value `@<class>` on an enum field that declares lifecycle classes SHALL match the values of that class (ontology-engine). A list field matches when any element does. A kind's declared default counts as its value when the entity omits the field. Filters combine with logical AND and apply before any text ranking. All values and keys SHALL bind as query parameters, so the operation exposes no raw SQL or string-interpolated filter.

`order` SHALL accept `when`, `created`, `updated`, `id`, `title`, `type` or a scalar field of the kinds in scope, with a leading `-` for descending; without it the order is by `ref`, or, when `text` is given, by match tier (vault-search). With both `text` and `order`, `order` SHALL apply over the `name` and `text` rows and no `related` row SHALL be returned. Rows SHALL page by keyset on `(sort value, ref)` with missing values last, so each entity appears once across pages. With `text` and no `order`, the `name` and `text` rows SHALL page by keyset on `(tier, score, ref)`, resuming after the cursor's row where it ranks now, so a write between two pages neither repeats a row nor moves the page; the `related` rows SHALL NOT be paged (vault-search). A cursor SHALL be bound to the query that minted it: replayed against another `text`, `type`, `parent`, link, `edge`, `where`, `order`, `facet` or `transitive`, it SHALL be refused with `cursor_mismatch`; a cursor not minted by this scheme SHALL be refused with `invalid_argument` (`details.argument == "cursor"`).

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

#### Scenario: text takes a list of phrasings

- **WHEN** `find(text=["replica divergence", "CRDT"])` is called
- **THEN** `total` and the `name` and `text` rows are those of `find(text="replica divergence")`
- **AND** an entity that says only "CRDT" is a `related` row

#### Scenario: a write between text pages repeats no row

- **GIVEN** four captures that say "connection pool"
- **WHEN** `find(text="connection pool", limit=2)` returns its first page, a capture titled "connection pool" or one saying it three times is written, and the second page is asked for with the cursor
- **THEN** no entity of the first page is on the second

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

### Requirement: A query can count its rows by one field

`query` (`find`) SHALL accept `facet`: one field name the `where` rules would accept as a key,
or `type`. With `facet`, the page SHALL carry `facets = {field, values}`, where `values` holds
up to 20 `{value, count}` over the whole match set — not only the rows `limit` keeps — ordered
by count descending, then value, and `truncated: true` when the field has more values than
`values` lists (absent otherwise), so the counts of a single-valued field add up to `total` or
say they do not. A link field's value SHALL be its ref, with `title` the entity's title (a value
the call may not see has none); a list field SHALL count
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

#### Scenario: a cut facet says so

- **GIVEN** twenty-two captures, each with its own `subtype`
- **WHEN** `find(type="capture", facet="subtype", limit=1)` is called
- **THEN** `facets.values` holds twenty values and `facets.truncated` is true

#### Scenario: a link facet value carries its title

- **GIVEN** two projects whose `origin` is person `12` "Robin Vale"
- **WHEN** `find(type="project", facet="origin")` is called
- **THEN** `facets.values` holds `{value: "person/12", count: 2, title: "Robin Vale"}`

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

### Requirement: a filter narrows the answer and never empties it by accident

A `where` entry on a link field SHALL name an entity, by ref or by name, resolved as an addressing
argument is: a value naming no entity SHALL be refused with `not_found`, and the entry SHALL match
the entities whose field links that entity (`!=`: those whose field does not). Only `=` and `!=`
SHALL apply to a link field. When `find` ranks a related tier under filters, every leg SHALL rank
within the entities the filters admit, before it takes its top candidates.

#### Scenario: a link field is filtered by the entity it names

- **GIVEN** a call whose `people` links `person/1` "Robin Vale"
- **WHEN** `find(type="call", where={"people": "person/1"})` or `where={"people": "Robin Vale"}` is called
- **THEN** the call is returned and counted

#### Scenario: a link filter naming no entity is refused

- **WHEN** `find(type="call", where={"people": "person/999"})` is called and no such entity exists
- **THEN** the call fails with `not_found`

#### Scenario: the related tier ranks inside the filters

- **GIVEN** many captures that match a question better than the one decision that also matches it
- **WHEN** `find(text=<the question>, type="decision")` is called
- **THEN** the decision is returned as a related row

### Requirement: Catch-up parses only the files whose size or modified time moved

The graph SHALL record, for every file it indexes, the file's size and modified time as they
were just before the file was read. A catch-up scan (at start, after a sync merge, on a
watcher burst) SHALL open a file only when it has no node, has no recorded stamp, or its
current size or modified time differs from the stamp. A file it opens whose content is
unchanged SHALL get its new stamp recorded and SHALL NOT be reported as modified. Removing a
file's node SHALL drop its stamp. The stamps SHALL be added to an existing graph without
emptying it: a graph without them is caught up by parsing every file once.

An edit that keeps a file's size and restores its old modified time is not detected by the
scan; it is picked up when the file next changes.

#### Scenario: An unchanged vault is not parsed

- **GIVEN** an indexed vault of five notes, none changed since
- **WHEN** the catch-up scan runs
- **THEN** it reports no divergence and parses no file

#### Scenario: An edit is parsed and reported

- **GIVEN** an indexed vault whose note `n2` was then edited
- **WHEN** the catch-up scan runs
- **THEN** it parses only `Notes/n2.md` and reports it modified

#### Scenario: A rewrite with the same bytes costs one parse

- **GIVEN** an indexed vault whose note `n1` got a new modified time and the same content
- **WHEN** the catch-up reconcile runs, and then the scan runs again
- **THEN** the first run parses only `Notes/n1.md` and reports nothing modified
- **AND** the second run parses no file

#### Scenario: A watcher burst uses the same stamps

- **GIVEN** an indexed vault whose note `n4` was edited and whose note `n0` was not
- **WHEN** the scan runs over the paths `Notes/n0.md` and `Notes/n4.md`
- **THEN** it parses only `Notes/n4.md` and reports it modified

#### Scenario: A graph from before the stamps keeps its nodes

- **GIVEN** an indexed graph file that has no stamps
- **WHEN** a2kay opens it and catches up
- **THEN** every node is still there, every file is parsed once
- **AND** the next scan parses no file

#### Scenario: A deleted file is still reported

- **GIVEN** an indexed vault whose note `n0` was deleted
- **WHEN** the catch-up scan runs
- **THEN** it reports `Notes/n0.md` deleted without parsing any file

### Requirement: Waiting link fields are reported

`validate_vault` SHALL report each link-field value that names no entity yet as a schema finding
with check `waiting_link`, severity `warn`, naming the entity, the field and the text, and SHALL
count them in `summary.waiting_link`. They SHALL NOT be counted as broken refs.

#### Scenario: A claim's evidence names a signal that does not exist
- **GIVEN** a claim whose `evidence` holds "Some missing signal", which names no entity
- **WHEN** `validate_vault` runs
- **THEN** one `waiting_link` finding names the claim, `evidence` and "Some missing signal"

### Requirement: find's where takes operator maps, null and plain values

`find(where=…)` SHALL accept a condition both as `{"field>=": v}` and as `{"field": {">=": v, "<": w}}`;
a value SHALL be text, a number or true/false; `{"field": null}` SHALL match entities with no value for
the field and `{"field!=": null}` those with one. An operator other than `=`, `!=`, `>=`, `>`, `<=`,
`<` SHALL be refused with the valid ones. A negative `limit` SHALL be refused `invalid_argument`.

#### Scenario: Two spellings, one condition
- **WHEN** `find(type="project", where={"created>=": "2020-01"})` and `where={"created": {">=": "2020-01"}}` are called
- **THEN** both return the same total

#### Scenario: Missing and present
- **GIVEN** projects 1 and 2 with `tags`, projects 10 and 100 without
- **WHEN** `where={"tags": null}` and `where={"tags!=": null}` are called
- **THEN** the first returns 10 and 100, the second 1 and 2

### Requirement: find's default order puts numbers in number order

Without `order`, `find` SHALL list rows by kind, then by id with an all-digit id compared as a number
and any other id after them as text, paging by keyset in that order.

#### Scenario: Ids 1, 2, 10, 100
- **WHEN** `find(type="project")` is called over projects 1, 2, 10 and 100
- **THEN** they come in that order
