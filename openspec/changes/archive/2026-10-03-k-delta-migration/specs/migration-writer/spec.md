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

### Requirement: A link to another entry of the run is resolved after every entry exists

A body placeholder `⟦k:<source path>|name⟧` SHALL be replaced, after all entries are created, with `[[type/id|name]]` for the entity migrated from that source path, or with `` `name` `` when none exists. The writer SHALL read the stored body, so a resumed run also replaces placeholders left by an earlier one.

#### Scenario: A sibling link resolves
- **GIVEN** entry A whose body links `⟦k:Inbox/b.md|bee⟧`, and entry B for `Inbox/b.md`
- **WHEN** the writer runs
- **THEN** A's body holds `[[capture/<B's id>|bee]]` and no placeholder
