## MODIFIED Requirements

### Requirement: Incremental per-file search reindex

The system SHALL support updating the search index for a single file without rebuilding the whole index: re-embedding (or removing) only that file's chunks, and marking the keyword index stale so the background refresher brings the keyword leg up to date. A full rebuild (`admin.reindex`) remains available but MUST NOT be required to reflect a single-file change.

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

### Requirement: Search index stays fresh on a2kay writes

The system SHALL keep the search index consistent with the vault for writes performed through a2kay's own verbs: each `entity.create`, `entity.update`, `entity.delete`, and `entity.move` SHALL incrementally update the search index for the file(s) it touched. The vector leg SHALL reflect the write when the verb returns, so a default (`hybrid`) search finds an agent's own edit at once; the keyword leg SHALL reflect it once the background keyword refresher settles. (Out-of-band edits remain a reconcile/reindex concern.)

#### Scenario: A created entity is immediately searchable

- **WHEN** `entity.create` writes a new entity with distinctive content
- **THEN** a subsequent `hybrid` search for that content returns the new entity without a manual reindex and before the keyword refresher runs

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

### Requirement: Search never builds the index on the request path

A search on an empty search index SHALL NOT build it. Under `serve`, an empty search index SHALL be built by the boot catch-up task in the background, in batches, with chunk embedding off the event loop. A search while that build runs SHALL return the hits indexed so far.

#### Scenario: A search on an empty index returns at once

- **GIVEN** a served vault whose search index is empty and whose build has not finished
- **WHEN** a `hybrid` search runs
- **THEN** it returns the hits indexed so far, possibly none, without building the index

#### Scenario: The boot task builds an empty index

- **GIVEN** a vault with notes "Fabrikam kickoff" and "Zephyr launch" and an empty search index
- **WHEN** `serve` starts and its boot catch-up finishes
- **THEN** both notes are found by `hybrid` and by `lex` search

### Requirement: The embedding model is warmed at serve start

`serve` SHALL start loading the embedding model in the background as it starts, without waiting for it before accepting connections. The model SHALL be loaded at most once per process, even when a search or a write needs it while the warm-up is still running; such a call SHALL wait for that one load. A warm-up that fails SHALL be logged and SHALL NOT stop the server; the first call that needs the model SHALL then fail as it does without a warm-up (`SearchAssetMissingError`).

#### Scenario: The first search after warm-up pays no model load

- **GIVEN** a served vault whose warm-up has finished
- **WHEN** the first `hybrid` search runs
- **THEN** no model load happens during the search

#### Scenario: A search during warm-up shares the one load

- **GIVEN** a warm-up in progress, held by a slow fake model loader
- **WHEN** a `hybrid` search needs the model
- **THEN** the search waits for that load and returns results
- **AND** the loader ran exactly once

#### Scenario: A missing model does not stop the server

- **GIVEN** an install with no embedding model on disk
- **WHEN** `serve` starts
- **THEN** the port accepts connections and one warning names the missing model
- **AND** a `hybrid` search fails with `SearchAssetMissingError`
