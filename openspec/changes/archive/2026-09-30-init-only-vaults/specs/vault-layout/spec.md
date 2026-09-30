## ADDED Requirements

### Requirement: Only init creates a vault

A vault SHALL be a folder containing `.a2kay/pack.yml`. `a2kay init [--pack kernel|k|none]`
SHALL be the only command that creates one: it writes the `.a2kay/` config tree and the
selected pack, the `.gitignore` managed region and `.gitattributes`, and `pack.yml` last. Init
on an existing vault SHALL create only what is missing and rewrite only the managed
`.gitignore` region; it SHALL NOT re-select the pack or change a file the owner wrote. Init
SHALL run no git command.

Every other command that opens a vault — `serve`, every verb on the CLI, `a2kay sync`,
migration — SHALL, in a folder without `.a2kay/pack.yml`, exit non-zero with "not a
knowledge base: run `a2kay init` here first", naming the folder, and SHALL create or change
nothing in it. Opening an existing vault SHALL write nothing into the vault.

#### Scenario: A command in a plain folder refuses and writes nothing

- **GIVEN** a folder holding only a `.gitignore` that lists `build/`
- **WHEN** `a2kay admin health` runs there
- **THEN** it exits non-zero with "not a knowledge base: run `a2kay init` here first"
- **AND** the folder still holds only the `.gitignore`, unchanged

#### Scenario: Serve refuses a folder that is not a vault

- **GIVEN** an empty folder
- **WHEN** `a2kay serve --vault <folder>` starts
- **THEN** it exits non-zero naming the folder and `a2kay init`, and the folder stays empty

#### Scenario: Init makes a vault, and running it again changes nothing

- **GIVEN** an empty folder
- **WHEN** `a2kay init` runs, and then runs again
- **THEN** after the first run `.a2kay/pack.yml`, `.a2kay/ontology/`, `.gitignore` and
  `.gitattributes` exist
- **AND** the second run leaves every file as the first run wrote it

#### Scenario: A cloned vault opens without init

- **GIVEN** a clone of a vault repository, whose `.a2kay/pack.yml` is committed
- **WHEN** `a2kay serve` starts there
- **THEN** it serves the vault without running init

#### Scenario: Opening a vault writes nothing into it

- **GIVEN** an initialized vault whose managed `.gitignore` region was edited by hand
- **WHEN** `a2kay admin health` runs
- **THEN** no file under the vault root changes

## MODIFIED Requirements

### Requirement: Portable vault config lives in `.a2kay/` at the vault root

The system SHALL keep all portable, user-evolved configuration inside a `.a2kay/` directory at the vault root, so that cloning or syncing the vault to another device carries the ontology, templates, skills, jobs, and discovery pitch with it. The directory layout SHALL be:

- `.a2kay/ontology/<type>.yml` — registered type schemas (user-evolved)
- `.a2kay/templates/<type>.md` — entity templates
- `.a2kay/skills/` — skill bundles surfaced via discovery
- `.a2kay/jobs/` — job scripts
- `.a2kay/prompt.md` — discovery pitch stub (server instructions seed)
- `.a2kay/pack.yml` — the installed pack, and the mark that this folder is a vault

`a2kay init` SHALL install the bootstrap ontology + templates there (not into the derived-data location).

#### Scenario: Fresh vault gets a `.a2kay/` config tree

- **GIVEN** a vault directory with no `.a2kay/`
- **WHEN** `a2kay init` runs against that directory
- **THEN** `.a2kay/ontology/` contains the bootstrap type schemas
- **AND** `.a2kay/templates/` contains the bootstrap templates
- **AND** the bootstrap is NOT written to `$A2KIT_CONFIG_HOME`

#### Scenario: Cloned vault is self-describing

- **GIVEN** a vault with a populated `.a2kay/ontology/` synced from another machine
- **WHEN** the instance opens the clone with an empty `$A2KIT_CONFIG_HOME`
- **THEN** the registered types match the synced ontology (no re-bootstrap, no overwrite)

### Requirement: Git bootstrap files ship in the vault

`a2kay init` SHALL write a `.gitignore` and `.gitattributes` at the vault root so the vault is git-ready out of the box. `.gitignore` SHALL exclude derived/machine-local paths that could leak in (e.g. `*.duckdb`, conversion cache) if a user relocates derived data into the vault, atomic-write temporaries (`.*.tmp`), and version-conflict siblings (`*.conflict.*.md`), inside an a2kay managed region. `.gitattributes` SHALL mark binary attachment paths (`raw/`, `artifacts/`) appropriately so diffs stay readable. Only `a2kay init` SHALL write or refresh these files.

Writing these files SHALL run no git command. The system SHALL NOT be described as bring-your-own-git: under `serve` the server commits every vault write and, when `history.remote` is `auto`, pushes to the remote (vault-history).

#### Scenario: Fresh vault is git-ready

- **GIVEN** a fresh vault initialized by `a2kay init`
- **WHEN** the user runs `git init` in the vault
- **THEN** a `.gitignore` and `.gitattributes` already exist at the root
- **AND** `*.duckdb`, `.*.tmp` and `*.conflict.*.md` are ignored

#### Scenario: Synchronization is off unless asked for

- **GIVEN** `A2KAY_HISTORY_REMOTE=off`
- **WHEN** a verb writes under `serve`
- **THEN** the write is committed locally and no remote is contacted

#### Scenario: Installing touches no repository

- **GIVEN** a folder that is already a git repository with a clean working tree
- **WHEN** `a2kay init` writes its bootstrap files
- **THEN** no commit is created and no remote is contacted

#### Scenario: An existing .gitignore gains the new entries without losing its own

- **GIVEN** a folder whose `.gitignore` already lists `Assets/*`
- **WHEN** `a2kay init` runs
- **THEN** `.gitignore` still lists `Assets/*` and now also lists `.*.tmp` and `*.conflict.*.md`
