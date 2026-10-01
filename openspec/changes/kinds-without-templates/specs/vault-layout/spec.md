## MODIFIED Requirements

### Requirement: Portable vault config lives in `.a2kay/` at the vault root

The system SHALL keep all portable, user-evolved configuration inside a `.a2kay/` directory at the vault root, so that cloning or syncing the vault to another device carries the ontology, skills, jobs, and discovery pitch with it. The directory layout SHALL be:

- `.a2kay/ontology/<type>.yml` — registered type schemas (user-evolved)
- `.a2kay/skills/` — skill bundles surfaced via discovery
- `.a2kay/jobs/` — job scripts
- `.a2kay/prompt.md` — discovery pitch stub (server instructions seed)
- `.a2kay/pack.yml` — the installed pack, and the mark that this folder is a vault

`a2kay init` SHALL install the bootstrap ontology there (not into the derived-data location).

#### Scenario: Fresh vault gets a `.a2kay/` config tree

- **GIVEN** a vault directory with no `.a2kay/`
- **WHEN** `a2kay init` runs against that directory
- **THEN** `.a2kay/ontology/` contains the bootstrap type schemas
- **AND** there is no `.a2kay/templates/`
- **AND** the bootstrap is NOT written to `$A2KIT_CONFIG_HOME`

#### Scenario: Cloned vault is self-describing

- **GIVEN** a vault with a populated `.a2kay/ontology/` synced from another machine
- **WHEN** the instance opens the clone with an empty `$A2KIT_CONFIG_HOME`
- **THEN** the registered types match the synced ontology (no re-bootstrap, no overwrite)
