## MODIFIED Requirements

### Requirement: Git bootstrap files ship in the vault

The system SHALL, when installing into a fresh vault, write a `.gitignore` and `.gitattributes` at the vault root so the vault is git-ready out of the box. `.gitignore` SHALL exclude derived/machine-local paths that could leak in (e.g. `*.duckdb`, conversion cache) if a user relocates derived data into the vault. `.gitattributes` SHALL mark binary attachment paths (`raw/`, `artifacts/`) appropriately so diffs stay readable.

Writing these files SHALL run no git commands. The system SHALL NOT be described as bring-your-own-git: `admin.synchronize` commits, pulls, resolves merge stages and pushes. That path SHALL be opt-in, gated by `A2KAY_SYNC_MODE`, which SHALL default to `off`.

#### Scenario: Fresh vault is git-ready

- **GIVEN** a fresh vault initialized by a2kay
- **WHEN** the user runs `git init` in the vault
- **THEN** a `.gitignore` and `.gitattributes` already exist at the root
- **AND** `*.duckdb` is ignored

#### Scenario: Installing touches no repository

- **GIVEN** a fresh vault that is already a git repository with a clean working tree
- **WHEN** a2kay writes its bootstrap files
- **THEN** no commit is created and no remote is contacted

#### Scenario: Synchronization is off unless asked for

- **GIVEN** an installation with `A2KAY_SYNC_MODE` unset
- **WHEN** `admin.synchronize` is invoked
- **THEN** it runs no git command, because the mode resolves to `off`
