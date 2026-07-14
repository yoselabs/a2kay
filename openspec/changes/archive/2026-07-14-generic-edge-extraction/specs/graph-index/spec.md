# graph-index

## ADDED Requirements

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

## MODIFIED Requirements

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
