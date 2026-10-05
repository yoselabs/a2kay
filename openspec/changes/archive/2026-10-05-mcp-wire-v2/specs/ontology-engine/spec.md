## ADDED Requirements

### Requirement: A kind may declare the fields that summarize it

A kind MAY declare `summary:`, a list of at most four of its field names, each a top-level
scalar field or a single-link field. Any other entry — a list, an object, an inline kind, an
undeclared name, or a fifth entry — SHALL fail the meta-schema naming the entry. `summary`
SHALL be read by the graph query to build a row's `summary` (graph-index) and shown by
`intro(kind=…)`. The bundled project, research, call, decision, signal and capture kinds SHALL
declare one, its domain-time field first where the kind has `time:`.

#### Scenario: a summary of scalar and link fields is accepted

- **GIVEN** a kind whose `summary` is `[status, horizon, part_of]`, where `part_of` is a `link[project]`
- **WHEN** it is validated
- **THEN** it is accepted

#### Scenario: a list field in a summary is refused

- **WHEN** a kind's `summary` names a `list[link[person]]` field
- **THEN** validation fails naming the field

### Requirement: An enum may group its values into lifecycle classes

An enum field MAY declare `classes:`, a mapping from a class name to a list of its values.
Each value SHALL belong to at most one class, and each listed value SHALL be one of the field's
enum values; anything else SHALL fail the meta-schema naming the value. Class names are free;
`live`, `open` and `done` are the conventional ones, and `intro`'s `map` counts the class named
`live`. A query `where` value `@<class>` on the field SHALL match the class's values
(graph-index). The bundled kinds with a status enum SHALL declare classes.

#### Scenario: classes over enum values are accepted

- **GIVEN** `capture.status` with enum `[new, parked, triaged, absorbed, dropped]` and `classes: {open: [new, parked], done: [triaged, absorbed, dropped]}`
- **WHEN** it is validated
- **THEN** it is accepted

#### Scenario: a value outside the enum or in two classes is refused

- **WHEN** a class lists `archived`, which is not in the enum, or `new` appears in both `open` and `done`
- **THEN** validation fails naming the value

### Requirement: A kind's description drops no part of a field

The operator's `a2kay ontology describe <kind>` SHALL describe each field with the same
definition `intro(kind=…)` returns (discovery-handshake), so neither drops a declared
`one_of`, lifecycle `classes`, an inline kind's nested fields or where an inherited field
comes from, and SHALL carry the kind's `time`, `summary` and `unique`.

#### Scenario: describe keeps one_of and the nested fields

- **WHEN** `ontology.describe("person")` is called on the kernel pack
- **THEN** its `employment` field carries the inline kind's `fields`
- **AND** `ontology.describe("ask")`'s `answer` field carries `one_of` `options`
