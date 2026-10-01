## MODIFIED Requirements

### Requirement: stage container nested one level under project or research

The system SHALL register the kernel `stage` type (`shape: container`,
`file_pattern="{parent_path}/stages/{slug}/README.md"`). The `project` and `research` types
SHALL include `stage` in their `children:` (`stage: "0..n"`). A `stage`'s `children:`
SHALL cover the leaf/container kinds it may hold (`decision`, `signal`, `artifact`,
`scoping_doc`, `register`, `journal`) and SHALL NOT include `stage`, enforcing a one-level cap
(no stage-in-stage). Stages are ordered by slug prefix (`01-`, `02-`); the type declares no
ordering link.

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
- **THEN** it fails validation because `stage` is not in a stage's `children:`
