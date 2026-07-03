## ADDED Requirements

### Requirement: Foldering resolution keys on composition cardinality

The system SHALL resolve a child entity's on-disk location so that a child whose composition maximum is 1 is placed as a flat file per its `file_pattern`, and a child whose composition maximum is greater than 1 is placed inside the grouping folder declared by its `file_pattern`. The grouping folder is not eagerly created; it materializes on disk when the first child of that kind is written (git does not track empty folders). Existing `{parent_path}` resolution is unchanged; this requirement fixes the interpretation of cardinality when resolving the target path.

#### Scenario: First card-n child materializes the grouping folder

- **GIVEN** `project` composition gives `adr` a maximum greater than 1 with `file_pattern="{parent_path}/decisions/{n:04}-{slug}.md"`
- **WHEN** the first `adr` is created under a project that has no `decisions/` folder yet
- **THEN** the adr file is written under `{parent_path}/decisions/` and the folder now exists

#### Scenario: card-1 child stays flat, no folder

- **GIVEN** `project` composition gives `timeline` a maximum of 1 with `file_pattern="{parent_path}/timeline.md"`
- **WHEN** a project's `timeline` is created
- **THEN** the timeline is written as `{parent_path}/timeline.md` with no per-kind folder introduced
