# vault-layout

## ADDED Requirements

### Requirement: A top-level `Archive/` folder is retained but never indexed

The system SHALL recognize a top-level `Archive/` directory at the vault root as a
retained-but-non-indexed location: content placed there (unabsorbed code trees, source files, or
anything the user wants to eyeball before deleting) stays in the working tree and git history and
remains user-visible, but is excluded from every derived index (graph and search). The exclusion
applies to the top-level `Archive/` only — an entity legitimately named `archive` deeper in the
tree is unaffected. `Archive/` is not machine-local derived data (it is not under `.a2kay/` and is
not git-ignored); it is durable, user-owned content the engine simply does not index.

#### Scenario: Archive content is present in the tree but absent from indexes

- **GIVEN** a Markdown file exists at `Archive/old-notes/scratch.md`
- **WHEN** the vault is indexed
- **THEN** the file remains on disk and in git
- **AND** no graph node and no search chunk is created from it

#### Scenario: A deep folder named archive is still indexed

- **GIVEN** an entity file under `Projects/136-a2kay/archive-notes/README.md`
- **WHEN** the vault is indexed
- **THEN** it is indexed normally (only the vault-root `Archive/` is excluded)
