## ADDED Requirements

### Requirement: An entry may name its parent by source path

An entry's `parent_source` SHALL name the `source_path` of another entry in the manifest, or a source path an existing entity's `k_source` names. The writer SHALL create parents before their children and pass the parent's URI on create. A `parent_source` that resolves to neither SHALL fail validation before anything is written.

#### Scenario: Research and its document in one run
- **GIVEN** a manifest with a `research` entry for `R/readme.md` and an `artifact` entry whose `parent_source` is `R/readme.md`, listed child first
- **WHEN** the writer runs
- **THEN** the artifact is created under the research

#### Scenario: An unknown parent fails before writing
- **GIVEN** an entry whose `parent_source` names no entry and no linked entity
- **WHEN** `migrate validate` runs
- **THEN** it fails and names the entry

### Requirement: An entry may carry one PDF

An entry's `attachment` SHALL be a path relative to the manifest's `source_root`, naming a PDF. On create the writer SHALL attach it to the new entity, recording its SHA-256. On update it SHALL NOT be sent again. A missing file or a non-PDF SHALL fail validation.

#### Scenario: A PDF lands with its hash
- **GIVEN** an artifact entry with `attachment: R/paper.pdf`
- **WHEN** the writer creates it
- **THEN** the artifact's attachment manifest lists `paper.pdf` with the file's SHA-256

#### Scenario: A non-PDF is refused
- **GIVEN** an entry with `attachment: R/deck.pptx`
- **WHEN** `migrate validate` runs
- **THEN** it fails and names the entry
