## MODIFIED Requirements

### Requirement: Parent composition is the canonical child structure

The system SHALL treat a parent type's `children` mapping (child kind → cardinality token) as the
single canonical declaration of which child kinds the parent contains and how many of each. A
child is stored as a file in the parent's folder. An `EntityType` SHALL expose its composition as
a mapping from child kind to `(min, max)`, where cardinality tokens map as `"1"`→(1,1),
`"0..1"`→(0,1), `"0..n"`→(0,unbounded), `"1..n"`→(1,unbounded). Composition is the shared source
read by foldering, referential validation, auto-emit, and `intro`. A relation to an entity that is
not a child is a link field.

#### Scenario: Composition derived from parent relations

- **WHEN** the `project` type declares `children: {timeline: "1", decision: "0..n"}`
- **THEN** the schema's composition reports `timeline → (1, 1)` and `decision → (0, unbounded)`

### Requirement: Fields declare links

A field MAY declare `type: link[<kinds>]` or `list[link[<kinds>]]`, where `<kinds>` is `any`, one
kind, or several kinds joined by `|` (`link[company|person]`). Each value of such a field SHALL be
a link from the entity to the named entity. `<kinds>` restricts which kinds the target may be;
`any` accepts every kind. The field name is the link's name.

#### Scenario: A link field is described with its target

- **GIVEN** a kind `person` with a field `employer` of type `list[link[company]]`
- **WHEN** the kind is described
- **THEN** the `employer` field reports type `list[link[company]]`

#### Scenario: A union link accepts each named kind and no other

- **GIVEN** a kind `project` with a field `origin` of type `link[company|person]`
- **WHEN** `origin` links a company, then a person, then a decision
- **THEN** the company and the person are accepted
- **AND** the decision is a `link_target` finding

### Requirement: The old claim keys are reported

A type definition declaring `supports_statements` or `default_strength` SHALL receive a
meta-schema finding naming the replacement: a `statements: list[statement]` field, or a field
`default`. A type definition declaring `required_relations` or `allowed_relations` SHALL receive a
finding naming `children:` for a child kind and a link field for any other target.

#### Scenario: supports_statements is reported

- **WHEN** a type definition declares `supports_statements: true`
- **THEN** the meta-schema finding names `statements: list[statement]`

#### Scenario: required_relations is reported

- **WHEN** a type definition declares `required_relations`
- **THEN** the meta-schema finding names `children:`

## ADDED Requirements

### Requirement: Every kind inherits the base kind's fields

The system SHALL ship a core `base` definition whose fields every registered kind inherits, and
it SHALL declare one field, `extra` of type `object`, in which any key may be stored. A kind MAY
declare a field of the same name to override an inherited one. `base` is not a kind: no entity has
type `base`, and it does not appear in `intro`. Nothing inside `extra` becomes an edge.

#### Scenario: A kind has extra without declaring it

- **GIVEN** a kind `project` whose definition does not mention `extra`
- **WHEN** a project is written with `extra: {k_source: "Projects/114-Planet Express/README.md"}`
- **THEN** it validates without an `undeclared_field` finding
