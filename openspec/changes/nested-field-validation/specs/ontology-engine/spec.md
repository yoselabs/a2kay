## ADDED Requirements

### Requirement: Fields may declare nested object sub-fields

The system SHALL allow a `FieldSpec` of type `object` or `list[object]` to declare a nested `fields` list — a tuple of child `FieldSpec`s describing the object's sub-fields (each with its own `name`/`type`/`required`/`enum`, recursively). The nested `fields` round-trip through the ontology store (YAML load/dump) alongside existing field metadata and are returned by `ontology.describe`. A flat field (any non-object type) has no `fields` and is unchanged.

#### Scenario: Nested fields round-trip through describe

- **GIVEN** a type registers a field `statements: list[object]` with child fields `content: string (required)`, `link: string`, `evidence: list[string]`
- **WHEN** the type is persisted and reloaded, then `ontology.describe` is called
- **THEN** the `statements` field reports `type = list[object]` and its nested `fields` are present and unchanged

#### Scenario: Flat field carries no nested fields

- **GIVEN** a type registers a flat field `title: string`
- **WHEN** the type is described
- **THEN** the `title` field has no nested `fields`
