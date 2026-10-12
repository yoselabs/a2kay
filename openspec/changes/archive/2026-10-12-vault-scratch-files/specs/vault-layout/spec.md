## MODIFIED Requirements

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
