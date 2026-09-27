## ADDED Requirements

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

## MODIFIED Requirements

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

## REMOVED Requirements

### Requirement: Pending edges record wikilink-vs-bare authorship

**Reason:** `origin` is set when the edge is made and never changes, so it already says whether the reference was written `[[x]]` (`wikilink`) or bare (`frontmatter_ref`); `authored` duplicated it.
**Migration:** Read `origin` in place of `authored`; a waiting edge has no `target_uri`.
