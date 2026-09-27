## ADDED Requirements

### Requirement: Fields declare links

A field MAY declare `type: link[<kind>]`, `link[any]`, `list[link[<kind>]]` or `list[link[any]]`.
Each value of such a field SHALL be a link from the entity to the named entity. `<kind>` restricts
which kind the target may be; `any` accepts every kind. The field name is the link's name.

#### Scenario: A link field is described with its target

- **GIVEN** a kind `person` with a field `employer` of type `list[link[company]]`
- **WHEN** the kind is described
- **THEN** the `employer` field reports type `list[link[company]]`

### Requirement: Inline kinds are stored inside their owner

A kind MAY declare `storage: inline` and `key: <field>`. An inline kind SHALL have no
`file_pattern`, SHALL NOT be creatable as an entity, and SHALL NOT appear among the vault's file
kinds. A field of another kind MAY declare `type: list[<inline kind>]`; each item of that field
is an instance of the inline kind. When the ontology loads, the owning field SHALL carry the
inline kind's fields, so it validates and is described like a nested field. The owning kind's
file SHALL keep only `type: list[<inline kind>]`.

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

### Requirement: statement is a core inline kind

The system SHALL ship `statement` as a core kind (`storage: inline`, `key: content`) with fields
`id` (string), `content` (string, required), `link` (`link[any]`), `evidence`
(`list[link[any]]`) and `attributed_to` (`link[any]`). A vault MAY override it and SHALL NOT
delete it.

#### Scenario: Every vault has statement

- **GIVEN** a vault installed with `pack="none"`
- **WHEN** the ontology loads
- **THEN** `statement` is an inline kind

### Requirement: Enums may be ordered

A field MAY declare `type: enum[a < b < c]`. Its values SHALL be exactly the listed ones, and the
listed order (weakest first) SHALL be shown when the kind is described.

#### Scenario: An ordered enum accepts its members only

- **GIVEN** a field `strength: enum[asserted < corroborated < documented]`
- **WHEN** an entity sets `strength: strong`
- **THEN** a `type_coerce` finding is reported

### Requirement: Fields may declare a default

A field MAY declare `default: <value>`. The default SHALL be what the graph records for an entity
that leaves the field out. It SHALL NOT be written into the entity's file.

#### Scenario: A default is not authored

- **GIVEN** `artifact.strength` with `default: documented`
- **WHEN** an artifact is created without `strength`
- **THEN** its file has no `strength` key

### Requirement: The old claim keys are reported

A type definition declaring `supports_statements` or `default_strength` SHALL receive a
meta-schema finding naming the replacement: a `statements: list[statement]` field, or a field
`default`.

#### Scenario: supports_statements is reported

- **WHEN** a type definition declares `supports_statements: true`
- **THEN** the meta-schema finding names `statements: list[statement]`

## REMOVED Requirements

### Requirement: Kinds opt into the canonical statements field

**Reason:** The `statements` shape is declared in the core `statement` kind (ADR 0038).
**Migration:** Replace `supports_statements: true` with a field `- name: statements, type: list[statement]`.

### Requirement: The statements convention round-trips as a flag, not a block

**Reason:** There is no flag; the owning field is authored and round-trips as written.
**Migration:** As above.
