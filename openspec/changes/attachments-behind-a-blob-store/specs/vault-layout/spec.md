## MODIFIED Requirements

### Requirement: Git bootstrap files ship in the vault

The system SHALL keep a `.gitignore` and a `.gitattributes` at the vault root so the vault is git-ready out of the box. Each SHALL carry one a2kay-managed block between fixed markers; when the file already exists the system SHALL write or replace only that block and SHALL preserve every line outside it. Rewriting the block with unchanged content SHALL leave the file byte-identical.

The `.gitignore` block SHALL exclude derived/machine-local paths that could leak in (e.g. `*.duckdb`, conversion cache) if a user relocates derived data into the vault, atomic-write temporaries (`.*.tmp`), version-conflict siblings (`*.conflict.*.md`), SHALL exclude `.a2kay/trash/`, and SHALL exclude the attachment folders of the real layout — `*.attachments/` beside a leaf entity and `attachments/` beside a container's `README.md` — so that `latest` bytes are never staged. `all_versions` bytes in those folders are committed explicitly by path (entity-attachments).

The `.gitattributes` block SHALL mark the attachment folders of the real layout as binary, and SHALL list, one line per exact path, every binary `all_versions` attachment with the git LFS filter (git matches attributes by path, so there is no folder or size pattern for it). That list SHALL be derived from the manifests and rewritten whenever a write adds, moves, changes the `keep` of, or removes such an attachment. The block SHALL NOT name a layout that does not exist (the former `raw/**`, `artifacts/**`).

Writing these files SHALL run no git commands. The system SHALL NOT be described as bring-your-own-git: under `serve` the server commits every vault write and, when `history.remote` is `auto`, pushes to the remote (vault-history).

#### Scenario: Fresh vault is git-ready

- **GIVEN** a fresh vault initialized by a2kay
- **WHEN** the user runs `git init` in the vault
- **THEN** a `.gitignore` and `.gitattributes` already exist at the root
- **AND** `*.duckdb`, `.*.tmp` and `*.conflict.*.md` are ignored

#### Scenario: Installing touches no repository

- **GIVEN** a fresh vault that is already a git repository with a clean working tree
- **WHEN** a2kay writes its bootstrap files
- **THEN** no commit is created and no remote is contacted

#### Scenario: Synchronization is off unless asked for

- **GIVEN** `A2KAY_HISTORY_REMOTE=off`
- **WHEN** a verb writes under `serve`
- **THEN** the write is committed locally and no remote is contacted

#### Scenario: The owner's own ignore rules survive

- **GIVEN** a vault whose `.gitignore` already ignores `Assets/*` and `Calls/`
- **WHEN** a2kay writes its bootstrap files
- **THEN** both lines are still present and unchanged
- **AND** the a2kay block is present once, listing `.*.tmp` and `*.conflict.*.md`

#### Scenario: The attributes name the real layout

- **WHEN** a2kay writes `.gitattributes`
- **THEN** it marks `*.attachments/` and `attachments/` folders binary
- **AND** it names neither `raw/**` nor `artifacts/**`

#### Scenario: A binary kept at all versions gets its own LFS line

- **GIVEN** `Notes/lab.attachments/scan.png` stored with `keep: all_versions`
- **WHEN** a2kay writes `.gitattributes`
- **THEN** the a2kay block holds `Notes/lab.attachments/scan.png filter=lfs diff=lfs merge=lfs -text`
- **AND** no text attachment has an LFS line

#### Scenario: A latest-only file is ignored by git

- **GIVEN** `Notes/meeting.attachments/mic.wav` stored with `keep: latest`
- **WHEN** `git check-ignore` is asked about it
- **THEN** git reports it ignored

## ADDED Requirements

### Requirement: The trash holds out-of-history bytes a write removed

The system SHALL keep `.a2kay/trash/` as the place bytes go when a write removes or replaces
bytes that are not in history. A trashed file SHALL keep its vault-relative path under a
per-write folder (`.a2kay/trash/<UTC timestamp>/<vault-relative path>`), so the operator can
restore it by moving it back. The trash SHALL be excluded from every derived index, SHALL
produce no change event, and SHALL NOT be committed. The system SHALL never empty it; emptying
it is a manual operator act.

#### Scenario: A trashed file keeps its path

- **GIVEN** a `latest` attachment `Notes/meeting.attachments/mic.wav`
- **WHEN** its entity is deleted
- **THEN** the bytes are at `.a2kay/trash/<timestamp>/Notes/meeting.attachments/mic.wav`

#### Scenario: The trash is invisible to indexes and history

- **GIVEN** files under `.a2kay/trash/`
- **WHEN** the vault is indexed and a commit runs
- **THEN** no graph node, search chunk, change event or commit includes them
