## MODIFIED Requirements

### Requirement: Native, self-contained search index

The system SHALL compute embeddings locally (a bundled transformer model) and store the search index in its own derived-data SQLite file (`search.sqlite`, WAL mode), ranking the dense leg by `sqlite-vec`'s `vec_distance_cosine` in a full scan (no ANN index) and the keyword leg by an FTS5 full-text index (BM25). Search MUST NOT require any external process, host configuration, network access at query time, or embedding API. The bundled embedding model and the `sqlite-vec` extension MUST be loadable offline; if either asset is missing the system SHALL fail loud with a clear message rather than attempt a network fetch.

#### Scenario: Search works with no network and no external service

- **GIVEN** a built search index and no network access
- **WHEN** `search(query=...)` is called
- **THEN** results are returned using only the in-process model and the local SQLite index

#### Scenario: A Python that cannot load extensions fails loud

- **GIVEN** a `sqlite3` module that refuses to load `sqlite-vec`
- **WHEN** the search store is opened
- **THEN** it raises `SearchAssetMissingError` naming the `sqlite_vec` asset

### Requirement: Incremental per-file search reindex

The system SHALL support updating the search index for a single file without rebuilding the whole index: replacing (or removing) only that file's chunks. The delete of the file's old chunks, the insert of its new ones and the keyword-index entries for both SHALL commit in one transaction, so the next keyword read reflects the change with no further work, and a write that fails or is killed part-way leaves the file's previous chunks in place. An updated chunk SHALL be written without an embedding; embedding it is background work and MUST NOT run inside the write. A full rebuild (`admin.reindex`) remains available but MUST NOT be required to reflect a single-file change. While the index is cold, an incremental update SHALL do nothing, because the build reads the file from disk.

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
- **THEN** a keyword (BM25) search for that term returns the updated file, and no keyword-index rebuild runs on that read

#### Scenario: A failed update keeps the file's previous chunks

- **GIVEN** a built search index holding file `a.md`
- **WHEN** an update of `a.md` fails after its old chunks were deleted
- **THEN** the transaction rolls back and `a.md`'s previous content is still searchable

#### Scenario: A write never loads the model

- **GIVEN** a built search index and an embedding model that cannot load
- **WHEN** `entity.create` writes a new entity
- **THEN** the create succeeds, its chunks exist without embeddings, and a later embedding pass fills them

### Requirement: Vector search does not depend on a persisted HNSW index

The search index SHALL rank vector similarity by a direct cosine scan over the stored vectors and SHALL NOT create, persist, or depend on an HNSW or other approximate-nearest-neighbour index (no `vec0` table). This keeps the dense leg exact and leaves nothing beyond the chunk rows to corrupt on an unclean shutdown.

#### Scenario: a built index contains no HNSW index

- **WHEN** the search index is built
- **THEN** no virtual table other than the FTS5 keyword index exists in the search file

#### Scenario: vector search still returns ranked results

- **WHEN** a vector query runs against the built index
- **THEN** it returns chunks ranked by cosine similarity, without relying on an ANN index

### Requirement: the embedder surfaces its (model_id, dim) state

The embedder SHALL surface its model identity and vector dimension as `(model_id, dim)`. The search
index SHALL store each vector as `dim` float32 values and SHALL name the model and dimension in its
built marker, so a change of model or dimension is a detectable, rebuild-triggering change rather
than a silent mixing of incompatible vectors.

#### Scenario: dimension drives the index schema

- **WHEN** the search index is built and embedded
- **THEN** each stored vector holds the embedder's `dim` float32 values
- **AND** the embedded document and query vectors are that same length

### Requirement: The keyword index keeps digits and rebuilds itself on a tokenizer change

The keyword (BM25) index SHALL keep digits in its tokens, so `R189`, `C22` and `2026` are terms, while keeping English stemming for prose and dropping English stopwords from a query. The index's built marker SHALL name the tokenizer configuration; an index built under another configuration SHALL be cold, and the cold path SHALL rebuild it. No read SHALL rebuild the keyword index.

#### Scenario: An index from before the change is rebuilt on first read

- **GIVEN** a search index whose built marker names a different tokenizer
- **WHEN** `search(query="R189")` runs
- **THEN** the index is cold and is rebuilt by the cold path, and research `326`, which mentions `R189`, is returned

#### Scenario: Ids and dates are whole terms

- **GIVEN** an entity whose body says `Ticket R189 filed 2026-09-14`
- **WHEN** `find(text="R189")` or `find(text="2026-09-14")` is called
- **THEN** that entity is a `text` row

## ADDED Requirements

### Requirement: Readers are not blocked by a write

A connection to the search index other than the writer — in the same process or another — SHALL open and read while a write transaction is in flight, and SHALL see the last committed index, never a half-written one.

#### Scenario: Another connection reads during a write

- **GIVEN** a built search index and a write transaction that has deleted a file's chunks but not committed
- **WHEN** another connection searches for that file's content
- **THEN** it returns the file, as of the last commit, without waiting for the write

#### Scenario: Another process reads during a write

- **GIVEN** a built search index and an open write transaction in this process
- **WHEN** a separate process opens the index file and runs a keyword query
- **THEN** it returns the last committed results

### Requirement: The any-word query uses the rarest terms of a long text

A `mode="lex"` search and the related tier's keyword leg SHALL query with at most the 25 terms of their text that are rarest in the index (fewest chunks containing the term's stem), dropping terms the index does not hold. A text of 25 terms or fewer SHALL be queried whole.

#### Scenario: A long document queries with its rarest terms

- **GIVEN** a built index and a 90-term document text in which `zephyrine` occurs in one chunk
- **WHEN** `search(text, mode="lex")` runs
- **THEN** the keyword query holds at most 25 terms, `zephyrine` among them, and the chunk holding `zephyrine` is a hit

### Requirement: The old DuckDB search file is removed on start

On start, the system SHALL remove a `search.duckdb` left in the derived-data directory by the previous store, with its `.wal` and `.rebuild` files, and SHALL NOT remove files set aside for a post-mortem (`*.corrupt-*`). The SQLite index SHALL then be built by the normal cold path.

#### Scenario: First start after the upgrade

- **GIVEN** a derived-data directory holding `search.duckdb` and `search.duckdb.wal`
- **WHEN** a2kay starts
- **THEN** both are gone, and the first `search` builds `search.sqlite` and returns results
