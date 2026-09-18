## ADDED Requirements

### Requirement: A type declares what its body is for

An `EntityType` SHALL carry a `body` policy declaring the role of the markdown body for entities of that type: `optional` (default — a body may exist and nothing is asserted about it), `expected` (the body carries the type's content), or `none` (the type is fully described by its frontmatter, and a body is an authoring mistake).

The policy SHALL be a property of the type beside `projection`, never an entry in `fields`: a `FieldSpec` names a frontmatter key, and a `body` key would be a second spelling of the file's own text.

A fourth mode, `derived`, SHALL NOT be declarable. A type carrying a `projection` has a machine-written body by definition, so its effective policy SHALL be resolved as `derived` from the presence of `projection` rather than declared a second time. Declaring `body` on a type that also declares `projection` SHALL be a schema-load error, so the two can never disagree.

Omitting `body` SHALL leave the type at `optional`, so every ontology written before this policy existed remains valid and asserts nothing new.

#### Scenario: An undeclared type is optional

- **GIVEN** an ontology type with no `body` key and no `projection`
- **WHEN** its schema is loaded
- **THEN** its effective body policy is `optional`

#### Scenario: A projected type is derived

- **GIVEN** a type declaring `projection` with no `body` key
- **WHEN** its schema is loaded
- **THEN** its effective body policy is `derived`

#### Scenario: Declaring both is refused

- **GIVEN** a type declaring both `projection` and `body: expected`
- **WHEN** its schema is loaded
- **THEN** a schema error names the type and says the projection already determines its body
