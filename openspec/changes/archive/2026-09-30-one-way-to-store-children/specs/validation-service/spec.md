## MODIFIED Requirements

### Requirement: A required relation is a child the entity must contain

A declared relation is a **child relation** when its target kind's `file_pattern` places it inside
the parent's folder (starts with `{parent_path}`), and a **link relation** otherwise (ADR 0027).
For a required child relation, `validate_vault` SHALL report `required_relation` for every entity
that contains, directly, fewer entities of that kind than the relation's minimum cardinality,
reading containment from the index; the reason SHALL name the entity, the relation and the child
kind. `validate_entity` SHALL NOT check a child relation, since one entity's frontmatter does not
show its children. A required link relation, or one that names no kind, SHALL be checked by
`validate_entity` as a frontmatter key. The finding is at warn severity by default.

#### Scenario: A project with its timeline passes

- **GIVEN** `Projects/007-acme/README.md` and `Projects/007-acme/timeline.md`, and no `timeline:` key
- **WHEN** `graph.validate_vault()` runs
- **THEN** no `required_relation` is reported for `project/7`

#### Scenario: A project without its timeline is reported

- **GIVEN** `Projects/007-acme/README.md` and no timeline file inside its folder
- **WHEN** `graph.validate_vault()` runs
- **THEN** a `required_relation` finding names `project/7`, `timeline` and the kind `timeline`

#### Scenario: A write does not check children

- **GIVEN** a project whose frontmatter has no `timeline:` key
- **WHEN** `validate_entity` runs on it
- **THEN** it reports no `required_relation`

#### Scenario: A required link relation is a frontmatter key

- **GIVEN** a kind requiring a relation `employer` to `company`, whose pattern is not inside the parent
- **WHEN** `validate_entity` runs on an entity with no `employer:` key
- **THEN** it reports `required_relation` `missing:employer`

## ADDED Requirements

### Requirement: A child is stored only as a file in its parent's folder

`validate_entity` SHALL report `relation_as_field` for a frontmatter key named after one of the
kind's child relations, at block severity by default, so a write that stores a child as a field is
refused. The reason SHALL name the key and where the child is stored instead. The doctor reports it
for files already on disk.

#### Scenario: A timeline written as a field is refused

- **GIVEN** a project
- **WHEN** it is written with `timeline: "[[timeline/7]]"` in its frontmatter
- **THEN** the write fails with `relation_as_field` naming `timeline`
