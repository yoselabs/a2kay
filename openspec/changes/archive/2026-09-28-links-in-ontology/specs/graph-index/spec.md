## ADDED Requirements

### Requirement: Inline items become owned nodes

For each item of a `list[<inline kind>]` field, the graph indexer SHALL derive one node with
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
per value, from the entity (or item node) to the target, with `edge_type` equal to the field
name. A value written `[[x]]` SHALL carry `authored="wikilink"`; a bare value found in a file
SHALL carry `authored="ref"`. Both resolve through the pending-and-bind path. For each
inline-kind field the indexer SHALL emit an edge from the owner to each item node with
`edge_type` equal to the field name and `origin="derived"`.

#### Scenario: A claim's links are edges named after its fields

- **GIVEN** a person statement with `link: "[[acme]]"`, `evidence: ["[[acme-contract]]"]`,
  `attributed_to: "[[sam-okoro]]"`, all existing
- **WHEN** the vault is indexed
- **THEN** a `statements` edge runs person → statement with `origin="derived"`
- **AND** `link`, `evidence` and `attributed_to` edges run from the statement to each target

#### Scenario: A missing evidence target binds later

- **GIVEN** a statement whose `evidence` names `[[future-invoice]]`, which does not exist
- **WHEN** the vault is indexed
- **THEN** an `evidence` edge is pending with `target_name_text="future-invoice"`
- **AND WHEN** `future-invoice` is created and links are resolved
- **THEN** the edge binds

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

The graph schema step introduced with this change SHALL make the next index pass re-derive every
entity, so edges under old names and stored `basis` properties do not survive the upgrade.

#### Scenario: Old edge names are gone after upgrade

- **GIVEN** a graph index holding `has_statement` and `supported_by` edges
- **WHEN** the store opens at the new schema version and the vault is indexed incrementally
- **THEN** no `has_statement` or `supported_by` edge remains

## MODIFIED Requirements

### Requirement: Edges are extracted from declared relations and explicit wikilinks only

The indexer SHALL emit a graph edge for a frontmatter field value in exactly three cases, and no
other:

1. **Declared link field** — the field is declared with a link type. The edge's `edge_type` is
   the field name (see "Link fields become edges named after the field").
2. **Explicit wikilink** — the value (or any element of a list value) is authored as `[[…]]`. The
   edge's `edge_type` is the field's declared relation name when the field matches one of the
   kind's declared relations (`allowed_relations`/`required_relations`), otherwise `references`.
3. **Declared-relation bare value** — the field name matches a declared relation of the entity's
   kind and the value is a bare id/name string. The edge's `edge_type` is that relation name.

A bare scalar or list value in a field that is none of these SHALL NOT become an edge; it is
projected as a `node_prop` only. `contained_in` (derived from the `parent_path` path-capture) and
body `[[wikilinks]]` are unaffected.

#### Scenario: A declared relation authored bare becomes a typed edge

- **GIVEN** a `person` kind declaring a relation `employer` (type `company`) and a person entity
  whose frontmatter has `employer: acme` where company `acme` exists
- **WHEN** the vault is indexed
- **THEN** an edge exists with `edge_type="employer"`, `source_node=<person>`,
  `target_node=<acme>`, `origin="frontmatter_ref"`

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

## REMOVED Requirements

### Requirement: Statements reify into fileless statement nodes

**Reason:** Generalised to any inline kind ("Inline items become owned nodes").
**Migration:** None; `statement` items still become `statement` nodes.

### Requirement: Statement node identity is deterministic over (subject, content)

**Reason:** Generalised ("Inline item identity is its id, else its key"); an authored `id` now wins.
**Migration:** None; items without `id` keep their uri.

### Requirement: Statement edges connect subject, object, and evidence

**Reason:** Edges are named after their field ("Link fields become edges named after the field").
**Migration:** Query `statements`, `link`, `evidence` in place of `has_statement`, `about`, `supported_by`.

### Requirement: Node index canonicalizes evidence strength

**Reason:** Replaced by field defaults ("Field defaults are node properties").
**Migration:** `default_strength: X` becomes `default: X` on the kind's `strength` field.

### Requirement: Statement basis is derived from resolved evidence strength

**Reason:** The graph stores no basis (ADR 0038).
**Migration:** Read each `evidence` target's `strength`; the strongest wins, `asserted` when none.
