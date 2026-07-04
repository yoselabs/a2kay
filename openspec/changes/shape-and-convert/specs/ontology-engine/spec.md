## ADDED Requirements

### Requirement: Shape is a declared kind property

The system SHALL allow a `KindSchema` to declare a `shape` of either `leaf` (a flat file whose basename carries the node's id/slug) or `container` (a per-node folder holding a `README.md` plus any children). `shape` is round-tripped through the ontology store (YAML load/dump) alongside the existing kind metadata. When `shape` is absent from a loaded kind (legacy ontologies predating this property), the system SHALL infer an effective shape from the `file_pattern`: `leaf` when the pattern's final path segment contains a node placeholder (`{id}`, `{slug}`, or an `{n...}` counter), otherwise `container`. When `shape` is declared, it MUST equal the shape implied by the `file_pattern`; a declared-vs-pattern disagreement is reported by `validate_vault` as a `schema_shape_mismatch` finding (warn-class), because the effective behavior still follows the pattern.

#### Scenario: Declared shape round-trips through the ontology store

- **GIVEN** a kind registers with `file_pattern="Areas/{id}-{slug}/README.md"` and `shape: container`
- **WHEN** the kind is persisted and reloaded, then `ontology.describe` is called
- **THEN** the kind reports `shape: container` unchanged

#### Scenario: Absent shape is inferred from the file pattern

- **GIVEN** a legacy kind loaded with `file_pattern="{parent_path}/decisions/{n:04}-{slug}.md"` and no declared `shape`
- **WHEN** the effective shape is resolved
- **THEN** it is `leaf` because the final segment carries the `{n}`/`{slug}` placeholder

#### Scenario: Declared shape disagreeing with the pattern is reported

- **GIVEN** a kind declares `shape: leaf` but `file_pattern="Areas/{id}-{slug}/README.md"` (a container pattern)
- **WHEN** `validate_vault` runs
- **THEN** a `schema_shape_mismatch` finding is reported for that kind (warn-class)
