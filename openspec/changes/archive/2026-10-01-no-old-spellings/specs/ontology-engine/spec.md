## MODIFIED Requirements

### Requirement: The old claim keys are reported

A type definition declaring `supports_statements` or `default_strength` SHALL receive a
meta-schema finding naming the replacement: a `statements: list[statement]` field, or a field
`default`. A type definition declaring `required_relations` or `allowed_relations` SHALL receive a
finding naming `children:` for a child kind and a link field for any other target, and those keys
SHALL NOT be read: they give the kind no composition and no links.

#### Scenario: supports_statements is reported

- **WHEN** a type definition declares `supports_statements: true`
- **THEN** the meta-schema finding names `statements: list[statement]`

#### Scenario: required_relations is reported

- **WHEN** a type definition declares `required_relations`
- **THEN** the meta-schema finding names `children:`
- **AND** the loaded kind has no composition from it
