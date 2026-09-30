## MODIFIED Requirements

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
