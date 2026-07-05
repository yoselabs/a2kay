# entity-crud

## ADDED Requirements

### Requirement: Entities self-declare their type in frontmatter

To make the vault readable by external OKF tooling, `create` SHALL write the entity's classifier into its frontmatter as `type: <type>`. `move`, which re-resolves the file pattern and may change the type, SHALL rewrite `type:` to the new path-inferred type. `update` preserves it untouched. Path-inference remains the **authority** — read and index continue to derive an entity's type from its `file_pattern`; the stored `type:` is a declared, OKF-readable mirror, never the source of truth.

#### Scenario: Create persists the declared type

- **WHEN** `entity.create(type="project", slug="example", frontmatter={"title": "Example"})` is called
- **THEN** the created entity's frontmatter contains `type: project`

#### Scenario: Move rewrites the declared type

- **GIVEN** an entity whose path-inferred type changes as a result of a move
- **WHEN** `entity.move(...)` re-resolves it to a new path with a different type
- **THEN** the moved entity's frontmatter `type:` is rewritten to the new path-inferred type

#### Scenario: Path inference stays authoritative

- **GIVEN** an entity read or indexed from the vault
- **WHEN** its type is determined
- **THEN** the type comes from the `file_pattern` match, not from the stored `type:` frontmatter
