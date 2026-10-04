## MODIFIED Requirements

### Requirement: Incremental per-file search reindex

The system SHALL support updating the search index for a single file without rebuilding the whole index: replacing (or removing) only that file's chunks and marking the keyword index stale so the background refresher brings the keyword leg up to date. An updated chunk SHALL be written without an embedding; embedding it is background work and MUST NOT run inside the write. A full rebuild (`admin.reindex`) remains available but MUST NOT be required to reflect a single-file change. While the index is cold, an incremental update SHALL do nothing, because the build reads the file from disk.

#### Scenario: Updating one file does not rebuild the whole index

- **GIVEN** a built search index over many files
- **WHEN** one file is incrementally updated
- **THEN** that file's new content is searchable and unrelated files' chunks are unchanged (no full re-embed)

#### Scenario: Removing a file drops only its chunks

- **GIVEN** a built search index
- **WHEN** a file is removed from the index
- **THEN** querying its former content no longer returns that file, and other files remain searchable

#### Scenario: Keyword leg stays fresh after an incremental edit

- **GIVEN** a built search index
- **WHEN** a file is incrementally updated with a new rare term
- **AND** the keyword refresher has settled
- **THEN** a keyword (BM25) search for that term returns the updated file

#### Scenario: A write never loads the model

- **GIVEN** a built search index and an embedding model that cannot load
- **WHEN** `entity.create` writes a new entity
- **THEN** the create succeeds, its chunks exist without embeddings, and a later embedding pass fills them

### Requirement: Search index stays fresh on a2kay writes

The system SHALL keep the search index consistent with the vault for writes performed through a2kay's own verbs: each `entity.create`, `entity.update`, `entity.delete`, and `entity.move` SHALL incrementally update the search index for the file(s) it touched, so an agent's own edits are searchable without a full reindex: the keyword leg once the background keyword refresher settles, the vector leg once the search-warm service embeds the new chunks. (Out-of-band edits remain a reconcile/reindex concern.)

#### Scenario: A created entity is immediately searchable

- **WHEN** `entity.create` writes a new entity with distinctive content
- **AND** the keyword refresher has settled
- **THEN** a subsequent `search` for that content returns the new entity without a manual reindex

#### Scenario: A deleted entity stops appearing in search

- **WHEN** `entity.delete` removes an entity
- **THEN** a subsequent `search` for its former content no longer returns it

#### Scenario: A moved entity is searchable at its new path

- **WHEN** `entity.move` relocates an entity
- **THEN** a subsequent `search` returns it at its new path and not the old one

## ADDED Requirements

### Requirement: The keyword index is rebuilt in the background, never on a search

A search SHALL NEVER rebuild the keyword (FTS) index. A write that changes indexed chunks SHALL mark the keyword index stale, durably, and notify a background refresher. Under `serve`, the refresher SHALL wait for about 2 seconds of quiet, then rebuild the keyword index once, off the event loop, with at most one rebuild running at a time. A write that lands during a rebuild SHALL cause one more rebuild after it. The stale mark SHALL be cleared only by a rebuild that started after the last write. A keyword search SHALL read the current keyword index, which may lag the latest writes until the refresher settles, and SHALL NOT fail because a rebuild is running. A stale mark found at serve start SHALL schedule a rebuild.

#### Scenario: A keyword search after a write does not rebuild

- **GIVEN** a served vault with a built search index
- **WHEN** `entity.update` writes person "Robin Vale" and a `lex` search runs at once
- **THEN** the search returns without rebuilding the keyword index

#### Scenario: A burst of writes costs one rebuild

- **WHEN** ten writes land within one second
- **THEN** after the quiet period the refresher rebuilds the keyword index once
- **AND** the stale mark is cleared

#### Scenario: A write during a rebuild gets its own rebuild

- **GIVEN** a keyword rebuild in progress
- **WHEN** `entity.create` writes note "Zephyr launch" with the rare term `quillback`
- **THEN** the stale mark stays set when that rebuild finishes and another rebuild follows
- **AND** a `lex` search for `quillback` then returns the note

#### Scenario: Keyword searches during a rebuild never fail

- **GIVEN** a keyword rebuild in progress
- **WHEN** `lex` searches run repeatedly until it finishes
- **THEN** every search returns results from the previous or the rebuilt index, and none raises

#### Scenario: A stale mark left by a crash is repaired at start

- **GIVEN** a search store whose keyword index is marked stale and a server that stopped before the rebuild
- **WHEN** `serve` starts
- **THEN** the refresher rebuilds the keyword index and clears the mark
