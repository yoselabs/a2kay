## MODIFIED Requirements

### Requirement: Every kind inherits the base kind's fields

The system SHALL ship a core `base` definition whose fields every registered kind inherits. It
SHALL declare the fields the engine reads on every entity — `title` (string), `aliases`
(`set[string]`) and `legal_name` (string) — `extra` of type `object`, in which any key may be
stored, and three link fields, each `set[link[any]]` and optional: `about` (what the entity is
about or serves), `related` (see also, no direction claimed) and `derived_from` (where it came
from: made from, or said in). A kind MAY declare a field of the same name to override an
inherited one. Inherited fields SHALL NOT be written into a kind's file. `base` is not a kind: no
entity has type `base`, and it does not appear in `intro`. Nothing inside `extra` becomes an
edge. An inherited link field SHALL be an edge whose `edge_type` is the field name, exactly as a
declared one.

#### Scenario: A kind has extra without declaring it

- **GIVEN** a kind `project` whose definition does not mention `extra`
- **WHEN** a project is written with `extra: {k_source: "Projects/114-Planet Express/README.md"}`
- **THEN** it validates without an `undeclared_field` finding

#### Scenario: A base link field is an edge on a kind that does not declare it

- **GIVEN** a kind `person` whose definition does not mention `related`
- **WHEN** a person is written with `related: ["[[project/7]]"]`
- **THEN** `project/7`'s backlinks list the person with `edge_type` `related`

### Requirement: Fields declare links

A field MAY declare `type: link[<kinds>]`, `set[link[<kinds>]]` or `list[link[<kinds>]]`, where
`<kinds>` is `any`, one kind, or several kinds joined by `|` (`link[company|person]`). Each value of
such a field SHALL be a link from the entity to the named entity. `<kinds>` restricts which kinds
the target may be; `any` accepts every kind. The field name is the link's name.

A `set[...]` field (`set[string]`, `set[link[<kinds>]]`, `set[<inline kind>]`) holds members with
no order and no duplicates; `update` changes it by `add` and `remove`, never by `fields`. A
`list[...]` field holds values in order and is replaced whole. `set[object]` is not a type: an
object member has no identity to match on.

#### Scenario: A link field is described with its target

- **GIVEN** a kind `person` with a field `employer` of type `set[link[company]]`
- **WHEN** the kind is described
- **THEN** the `employer` field reports type `set[link[company]]`

#### Scenario: A set type is described as declared

- **GIVEN** a kind `claim` with a field `evidence` of type `set[link[signal]]`
- **WHEN** the kind is described
- **THEN** the `evidence` field reports type `set[link[signal]]` and `list: true`

#### Scenario: A set of objects is not a type

- **WHEN** a kind declares a field of type `set[object]`
- **THEN** the kind is refused as malformed

#### Scenario: A union link accepts each named kind and no other

- **GIVEN** a kind `project` with a field `origin` of type `link[company|person]`
- **WHEN** `origin` links a company, then a person, then a decision
- **THEN** the company and the person are accepted
- **AND** the decision is a `link_target` finding

### Requirement: Inline kinds are stored inside their owner

A kind MAY declare `storage: inline` and `key: <field>`. An inline kind SHALL have no
`file_pattern`, SHALL NOT be creatable as an entity, and SHALL NOT appear among the vault's file
kinds. A field of another kind MAY declare `type: list[<inline kind>]` or `set[<inline kind>]`;
each item of that field is an instance of the inline kind. In a set, items are matched by their
`id`, else by the inline kind's key. When the ontology loads, the owning field SHALL carry the
inline kind's fields, so it validates and is described like a nested field. The owning kind's
file SHALL keep only the type as declared.

#### Scenario: An owning field validates against the inline kind

- **GIVEN** the inline kind `statement` with required field `content`, and a kind `person` with
  field `statements: list[statement]`
- **WHEN** a person sets `statements: [{link: "[[acme]]"}]`
- **THEN** a `type_coerce` finding names the missing `content`

#### Scenario: The expansion is not written back

- **GIVEN** a loaded kind with `statements: list[statement]`
- **WHEN** the kind is persisted
- **THEN** its file declares `statements` with `type: list[statement]` and no nested fields

#### Scenario: An inline kind cannot be created

- **WHEN** an agent creates an entity of type `statement`
- **THEN** the create is refused as an unknown type
