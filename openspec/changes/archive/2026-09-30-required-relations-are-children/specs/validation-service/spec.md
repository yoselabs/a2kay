## ADDED Requirements

### Requirement: A required relation is a child the entity must contain

A required relation that names a kind is part of its kind's composition (ADR 0027). `validate_vault`
SHALL report `required_relation` for every entity that contains, directly, fewer entities of that
kind than the relation's minimum cardinality, reading containment from the index. The reason SHALL
name the entity, the relation and the child kind. `validate_entity` SHALL NOT check a required
relation that names a kind, since one entity's frontmatter does not show its children. A required
relation that names no kind SHALL still be checked by `validate_entity` as a frontmatter key. The
finding is at warn severity by default.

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
