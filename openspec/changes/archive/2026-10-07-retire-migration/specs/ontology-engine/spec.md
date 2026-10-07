## ADDED Requirements

### Requirement: A file kind declares its shape

Every file-stored `EntityType` SHALL declare a `shape` of either `leaf` (a flat file that owns no folder and holds no children) or `container` (a per-node folder holding a `README.md` plus any children). `shape` is round-tripped through the ontology store (YAML load/dump) alongside the existing type metadata. An ontology file that declares a `file_pattern` and no `shape` SHALL be refused when it loads, with a reason naming the kind; the system SHALL NOT infer a shape. A kind with `storage: inline` has no file and declares no `shape`. The declared `shape` MUST equal the shape implied by the `file_pattern`: `container` when one of the node's own identity placeholders (`{id}` or `{slug}`) appears in a directory (non-final) segment of the pattern, otherwise `leaf`; `{parent_path}` is the parent's path and never makes a container. A declared-vs-pattern disagreement is reported by `validate_vault` as a `schema_shape_mismatch` finding (warn-class).

#### Scenario: Declared shape round-trips through the ontology store

- **GIVEN** a type registers with `file_pattern="Areas/{id}-{slug}/README.md"` and `shape: container`
- **WHEN** the type is persisted and reloaded, then `ontology.describe` is called
- **THEN** the type reports `shape: container` unchanged

#### Scenario: A file kind with no shape is refused

- **GIVEN** an ontology file `decision.yml` with `file_pattern: "{parent_path}/decisions/{n:04}-{slug}.md"` and no `shape`
- **WHEN** the ontology loads
- **THEN** it is refused with a reason naming `decision` and the missing `shape`

#### Scenario: Declared shape disagreeing with the pattern is reported

- **GIVEN** a type declares `shape: leaf` but `file_pattern="Areas/{id}-{slug}/README.md"` (a container pattern)
- **WHEN** `validate_vault` runs
- **THEN** a `schema_shape_mismatch` finding is reported for that type (warn-class)

## REMOVED Requirements

### Requirement: Shape is a declared type property

**Reason**: a missing `shape` was inferred for ontologies older than the property; every ontology now declares it.
**Migration**: replaced by "A file kind declares its shape".
