# ontology-engine

## ADDED Requirements

### Requirement: Fields declare read-side name aliases

A `FieldSpec` MAY declare `aliases`, an ordered list of alternative frontmatter keys that stand in for the canonical field name when **reading** an entity's frontmatter. Aliases are a parse-side compatibility concern: they let a vault authored with a foreign vocabulary (e.g. `name:` for a label) resolve against a kind that declares the canonical key (e.g. `title:`). Aliases have no effect on the write path — entities are still written with the canonical key. The system SHALL expose a single shared resolver so every read-side consumer resolves a field identically.

#### Scenario: Aliases round-trip through the ontology YAML

- **WHEN** a kind whose `FieldSpec` declares `aliases: [name]` is persisted and reloaded from its ontology YAML
- **THEN** the reloaded `FieldSpec` carries the same aliases as a tuple, and a `FieldSpec` with no aliases omits the key from its serialized form

#### Scenario: field_value returns the canonical value, else the first present alias

- **WHEN** `field_value(frontmatter, fieldspec)` is called for a field whose canonical key is absent but an alias key is present
- **THEN** it returns the value under the first present alias in declared order
- **AND** when the canonical key is present it returns the canonical value regardless of any alias
- **AND** when neither the canonical key nor any alias is present it returns `None`

#### Scenario: field_present reflects key existence under canonical or alias

- **WHEN** `field_present(frontmatter, fieldspec)` is called
- **THEN** it returns true iff the canonical key OR any declared alias key exists in the frontmatter, independent of the value (a key present with a `null` value still counts as present)

#### Scenario: label_field resolves a kind's human-label field

- **WHEN** `label_field(schema)` is called
- **THEN** it returns the kind's `title` `FieldSpec` when declared, otherwise its `display_name` `FieldSpec`, otherwise `None`
