# vault-layout Specification

## Purpose
TBD - created by archiving change a2kay-foundation. Update Purpose after archive.
## Requirements
### Requirement: Portable vault config lives in `.a2kay/` at the vault root

The system SHALL keep all portable, user-evolved configuration inside a `.a2kay/` directory at the vault root, so that cloning or syncing the vault to another device carries the ontology, templates, skills, jobs, and discovery pitch with it. The directory layout SHALL be:

- `.a2kay/ontology/<kind>.yml` — registered kind schemas (user-evolved)
- `.a2kay/templates/<kind>.md` — entity templates
- `.a2kay/skills/` — skill bundles surfaced via discovery
- `.a2kay/jobs/` — job scripts
- `.a2kay/prompt.md` — discovery pitch stub (server instructions seed)

On first run against a vault with no `.a2kay/`, the system SHALL install the bootstrap ontology + templates there (not into the derived-data location).

#### Scenario: Fresh vault gets a `.a2kay/` config tree

- **GIVEN** a vault directory with no `.a2kay/`
- **WHEN** the instance initializes against that vault
- **THEN** `.a2kay/ontology/` contains the bootstrap kind schemas
- **AND** `.a2kay/templates/` contains the bootstrap templates
- **AND** the bootstrap is NOT written to `$A2KIT_CONFIG_HOME`

#### Scenario: Cloned vault is self-describing

- **GIVEN** a vault with a populated `.a2kay/ontology/` synced from another machine
- **WHEN** the instance initializes against the clone with an empty `$A2KIT_CONFIG_HOME`
- **THEN** the registered kinds match the synced ontology (no re-bootstrap, no overwrite)

### Requirement: Derived data and secrets live outside the vault

The system SHALL store derived and machine-local data under `$A2KIT_CONFIG_HOME/a2kay/` (NOT in the vault), namely: `registry.yml` (vault path + instance registry), `graph.duckdb`, `activity.duckdb`, conversion cache, and provider tokens. These artifacts are reproducible from the vault (graph) or machine-local secrets (tokens) and MUST NOT be committed to the vault's git history.

#### Scenario: Derived data is reconstructable

- **GIVEN** an instance whose `$A2KIT_CONFIG_HOME/a2kay/<instance>/graph.duckdb` is deleted
- **WHEN** `admin.reindex` runs against the vault
- **THEN** the graph index is fully rebuilt from the vault files
- **AND** no vault content is lost

### Requirement: Git bootstrap files ship in the vault

The system SHALL, when installing into a fresh vault, write a `.gitignore` and `.gitattributes` at the vault root so the vault is git-ready out of the box. `.gitignore` SHALL exclude derived/machine-local paths that could leak in (e.g. `*.duckdb`, conversion cache) if a user relocates derived data into the vault. `.gitattributes` SHALL mark binary attachment paths (`raw/`, `artifacts/`) appropriately so diffs stay readable. v0.1 is bring-your-own-git: the system writes these files but does not run git commands.

#### Scenario: Fresh vault is git-ready

- **GIVEN** a fresh vault initialized by a2kay
- **WHEN** the user runs `git init` in the vault
- **THEN** a `.gitignore` and `.gitattributes` already exist at the root
- **AND** `*.duckdb` is ignored

