# vault-layout Specification

## Purpose
Where things live, and what that placement means. Portable per-vault config lives in `.a2kay/` at the vault root and travels with the vault; derived data and secrets live outside it, because they are rebuildable or must not be synced. Git bootstrap files ship inside the vault, and a top-level `Archive/` folder is retained on disk but never indexed.

## Requirements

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

### Requirement: Derived data and secrets live outside the vault

The system SHALL store derived and machine-local data under `$A2KIT_CONFIG_HOME/a2kay/` (NOT in the vault), namely: `registry.yml` (vault path + instance registry), `graph.sqlite`, `search.sqlite`, the audit log `audit.jsonl` with its rotated `audit.jsonl.1`–`.4`, `runs.sqlite`, the `owner.lock` file, conversion cache, and provider tokens. These artifacts are reproducible from the vault (graph, search), machine-local logs (audit, runs) or machine-local secrets (tokens), and MUST NOT be committed to the vault's git history.

#### Scenario: Derived data is reconstructable

- **GIVEN** an instance whose `$A2KIT_CONFIG_HOME/a2kay/<instance>/graph.sqlite` is deleted
- **WHEN** `admin.reindex` runs against the vault
- **THEN** the graph index is fully rebuilt from the vault files
- **AND** no vault content is lost

### Requirement: Git bootstrap files ship in the vault

`a2kay init` SHALL write a `.gitignore` and `.gitattributes` at the vault root so the vault is git-ready out of the box. Each SHALL carry one a2kay-managed region between fixed markers; when the file already exists `a2kay init` SHALL write or replace only that region and SHALL preserve every line outside it. Rewriting the region with unchanged content SHALL leave the file byte-identical. Only `a2kay init` SHALL write or refresh these files.

`.gitignore` SHALL exclude derived/machine-local paths that could leak in (e.g. `*.duckdb`, conversion cache) if a user relocates derived data into the vault, atomic-write temporaries (`.*.tmp`), version-conflict siblings (`*.conflict.*.md`), Python bytecode (`__pycache__/`, `*.py[cod]`), the operating systems' folder files (`.DS_Store`, `._*`, `Thumbs.db`, `desktop.ini`), and editor and office scratch files (`*.swp`, `*~`, `~$*`, `.~lock.*#`). It SHALL NOT match an entity's markdown file or an attachment by its ordinary name.

`.gitattributes` SHALL route every file in the attachment folders of the real layout (`*.attachments/` beside a leaf entity, `attachments/` beside a container's `README.md`, at any depth) through the git LFS filter, and SHALL except the text extensions (entity-attachments), matched case-insensitively, so they stay ordinary git content with git's default diff, merge and line-ending handling. The region SHALL depend on no vault content, so no write changes it. It SHALL NOT name a layout that does not exist (the former `raw/**`, `artifacts/**`).

Writing these files SHALL run no git command. The system SHALL NOT be described as bring-your-own-git: under `serve` the server commits every vault write and, when `history.remote` is `auto`, pushes to the remote (vault-history).

#### Scenario: Fresh vault is git-ready

- **GIVEN** a fresh vault initialized by `a2kay init`
- **WHEN** the user runs `git init` in the vault
- **THEN** a `.gitignore` and `.gitattributes` already exist at the root
- **AND** `*.duckdb`, `.*.tmp` and `*.conflict.*.md` are ignored

#### Scenario: Scratch files stay out of history and notes stay in

- **GIVEN** a git repository the owner ran `a2kay init` in
- **WHEN** git is asked whether `.a2kay/jobs/__pycache__/stamp.cpython-312.pyc`, `Notes/.DS_Store`, `Notes/._Harbor.md`, `Notes/Thumbs.db`, `Notes/~$deck.pptx`, `Notes/.~lock.deck.pptx#` and `Notes/Harbor.md.swp` are ignored
- **THEN** every one of them is ignored
- **AND** `Projects/7/README.md` is not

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

#### Scenario: An existing .gitattributes keeps the owner's lines

- **GIVEN** a folder whose `.gitattributes` holds `*.psd binary` and the former `raw/** binary` line
- **WHEN** `a2kay init` runs
- **THEN** `*.psd binary` is still present and unchanged
- **AND** the a2kay region is present once and names neither `raw/**` nor `artifacts/**`

#### Scenario: Attachment binaries route to LFS and text does not

- **WHEN** git is asked for the `filter` attribute of `Notes/lab.attachments/scan.png`, `Projects/042-x/attachments/deck.PPTX` and `Notes/lab.attachments/data.CSV`
- **THEN** the first two are `lfs`
- **AND** the third is unset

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

### Requirement: An entity's location is declared once, in its type

No module SHALL spell the filesystem location of an entity. Where a type's entities live
is declared by that type's `file_pattern`, and code that needs the location SHALL resolve
it from the ontology.

Where a vault's pack does not register the type at all — an identity kernel on a vault
with no `profile` kind is the real case — a single declared fallback SHALL provide the
answer. That fallback SHALL exist in exactly one module.

#### Scenario: Moving a type in the ontology moves the code with it

- **GIVEN** a registered `profile` type whose `file_pattern` places its kernel at one path
- **WHEN** the type's `file_pattern` is changed
- **THEN** every reader of the kernel resolves the new location, with no code change

#### Scenario: A vault without the type still finds its kernel

- **GIVEN** a vault built from a pack that registers no `profile` type
- **WHEN** the kernel's location is resolved
- **THEN** the single declared fallback answers, and the kernel is readable

### Requirement: Derived, config and archived files are one statement each

The system SHALL state in one place which files are derived (machine-written siblings),
which are a2kay's own config tree, and which are retained-but-excluded. The three SHALL be
separately answerable, because they mean different things: a derived file is a2kay's own
output, an archived file is the user's, deliberately parked.

A derived file SHALL be excluded from every derived index, SHALL produce no change event
— so a regenerating job cannot fire itself on its own output — and SHALL NOT be
synchronized.

The archived exclusion SHALL key on the first path segment only, so a directory named
`archive` deeper in the tree is ordinary content.

#### Scenario: A derived file produces no event

- **GIVEN** a job that writes an entity's derived overlay
- **WHEN** the overlay is written
- **THEN** no change event is published, and the job's own trigger does not fire again

#### Scenario: A nested archive folder is ordinary content

- **GIVEN** an entity at a path containing a lower-case `archive` directory below the top level
- **WHEN** the vault is indexed
- **THEN** that entity is indexed normally

#### Scenario: Every walker agrees on what is indexable

- **GIVEN** the graph index, the reconciler and the filesystem watcher
- **WHEN** each decides whether a path is vault content
- **THEN** all three consult the same statement of the rules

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
