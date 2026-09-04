# stage-kind Specification

## Purpose
The `stage` container, nested one level under a project or a research: the coarse phase structure a long-running effort is divided into.

## Requirements
### Requirement: stage container nested one level under project or research

The system SHALL register the kernel `stage` type (`shape: container`,
`file_pattern="{parent_path}/stages/{slug}/README.md"`). The `project` and `research` types
SHALL include `stage` in their `allowed_relations` (`0..n`). A `stage`'s `allowed_relations`
SHALL cover the leaf/container kinds it may hold (`decision`, `signal`, `artifact`,
`scoping_doc`, `register`, `journal`) and SHALL NOT include `stage`, enforcing a one-level cap
(no stage-in-stage). Stages are ordered by slug prefix (`01-`, `02-`); the type declares no
ordering relation.

#### Scenario: stage created under a project

- **GIVEN** project P134 exists at `Projects/134-Globex Analytics-presale/`
- **WHEN** `entity.create(type="stage", parent="P134", slug="02-poc-pitch")` is called
- **THEN** the file is created at `Projects/134-Globex Analytics-presale/stages/02-poc-pitch/README.md`

#### Scenario: any allowed kind nests inside a stage

- **GIVEN** a `stage` exists at `.../stages/02-poc-pitch/`
- **WHEN** `entity.create(type="decision", parent=<stage>, slug="scope")` is called
- **THEN** the file is created at `.../stages/02-poc-pitch/decisions/0001-scope.md`

#### Scenario: stage-in-stage rejected

- **GIVEN** a `stage` exists
- **WHEN** `entity.create(type="stage", parent=<stage>, slug="nested")` is called
- **THEN** it fails validation because `stage` is not in a stage's `allowed_relations`

### Requirement: stage nests under research too

A `stage` SHALL be creatable under a `research` parent (research rounds), with the same
one-level cap and folder shape.

#### Scenario: research round as a stage

- **GIVEN** research R270 exists at `Researches/270-a2kit-structural-audit/`
- **WHEN** `entity.create(type="stage", parent="R270", slug="01-round-1")` is called
- **THEN** the file is created at `Researches/270-a2kit-structural-audit/stages/01-round-1/README.md`

