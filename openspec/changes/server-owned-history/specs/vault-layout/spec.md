## MODIFIED Requirements

### Requirement: Git bootstrap files ship in the vault

The system SHALL, when installing into a fresh vault, write a `.gitignore` and `.gitattributes` at the vault root so the vault is git-ready out of the box. `.gitignore` SHALL exclude derived/machine-local paths that could leak in (e.g. `*.duckdb`, conversion cache) if a user relocates derived data into the vault, atomic-write temporaries (`.*.tmp`), version-conflict siblings (`*.conflict.*.md`), and `.a2kay/trash/`. `.gitattributes` SHALL mark binary attachment paths (`raw/`, `artifacts/`) appropriately so diffs stay readable.

Writing these files SHALL run no git commands. The system SHALL NOT be described as bring-your-own-git: under `serve` the server commits every vault write and, when `history.remote` is `auto`, pushes to the remote (vault-history).

#### Scenario: Fresh vault is git-ready

- **GIVEN** a fresh vault initialized by a2kay
- **WHEN** the user runs `git init` in the vault
- **THEN** a `.gitignore` and `.gitattributes` already exist at the root
- **AND** `*.duckdb`, `.*.tmp` and `*.conflict.*.md` are ignored

#### Scenario: Synchronization is off unless asked for

- **GIVEN** `A2KAY_HISTORY_REMOTE=off`
- **WHEN** a verb writes under `serve`
- **THEN** the write is committed locally and no remote is contacted

#### Scenario: Installing touches no repository

- **GIVEN** a fresh vault that is already a git repository with a clean working tree
- **WHEN** a2kay writes its bootstrap files
- **THEN** no commit is created and no remote is contacted

#### Scenario: An existing .gitignore gains the new entries without losing its own

- **GIVEN** a vault whose `.gitignore` already lists `Assets/*`
- **WHEN** a2kay ensures its bootstrap files
- **THEN** `.gitignore` still lists `Assets/*` and now also lists `.*.tmp` and `*.conflict.*.md`

### Requirement: The file storage is the one reader of a kind's layout

How an entity is laid out as files — its folder, its file name, zero-padding, a `{n}`
position, and whether its id is written in the name or in frontmatter — SHALL be decided
by the file storage alone. A kind's `file_pattern` and `shape` SHALL remain authored keys in
its ontology file and SHALL be read only by the file storage.

The file storage SHALL answer, for a vault-relative path and its frontmatter, which entity
the file is (type, id, address), by one rule. Every module that walks vault files — the
graph indexer, the search index, the reconciler, history (naming the entities a commit
touched), the validation gate and migration provenance — SHALL obtain entities from the file
storage rather than matching patterns or parsing frontmatter itself.

#### Scenario: Sync and the graph name a file the same way

- **GIVEN** a dirty file `Projects/085-acme/README.md` that the graph has not indexed yet
- **WHEN** the boot recovery commit names the entities it touched
- **THEN** it writes `A2kay-Entity: kay://entity/project/85`, the same entity the indexer
  produces for that file

#### Scenario: A walker cannot bypass the rule

- **GIVEN** the import contracts
- **WHEN** a module outside the file storage imports the pattern engine
- **THEN** the architecture check fails
