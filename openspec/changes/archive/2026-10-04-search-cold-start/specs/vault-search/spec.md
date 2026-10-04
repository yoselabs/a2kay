## MODIFIED Requirements

### Requirement: Agent-facing hybrid search verb

The system SHALL expose a `search` verb (slug `search`) on the agent surfaces (MCP/API/CLI) with the signature `search(query, limit=8, kinds?, mode="hybrid")`. It SHALL perform hybrid retrieval — keyword (BM25) and dense semantic (vector cosine) — fused into a single ranking, and return a page of hits. Each hit MUST include `node_uri`, `type`, `file`, `line`, `snippet`, and `score`, so a caller can find-then-read and join the hit to the graph. When `kinds` is given, both legs SHALL rank only chunks of those entity kinds. When `mode` is `lex`, the system SHALL run the keyword leg only and SHALL NOT load the embedding model, including when the search index is cold and must be built first. The dense leg SHALL rank only chunks that already carry an embedding; a chunk not yet embedded is still reachable through the keyword leg.

#### Scenario: Hybrid search returns the canonical document first

- **GIVEN** a vault indexed for search containing a document about optimistic concurrency
- **WHEN** `search(query="optimistic concurrency if_version")` is called
- **THEN** the top hit's `file` is that document and the hit carries its `node_uri`, `line`, and a `score`

#### Scenario: Exact-term query is served by the keyword leg

- **GIVEN** an indexed vault
- **WHEN** `search` is called with a rare exact token that appears verbatim in one chunk
- **THEN** that chunk appears in the results (BM25 leg contributes it even if the dense leg ranks it low)

#### Scenario: Kinds narrow both legs

- **GIVEN** a statement mentioning "Acme" and a project titled "Acme"
- **WHEN** `search(query="Acme", kinds=["statement"], mode="lex")` is called
- **THEN** every hit has `type` `statement`

#### Scenario: A cold keyword search never loads the model

- **GIVEN** a vault whose search index has never been built
- **WHEN** `search(query=..., mode="lex")` is called
- **THEN** the index is built and hits are returned without loading the embedding model

#### Scenario: Unembedded chunks are skipped by the dense leg only

- **GIVEN** an index where some chunks have no embedding yet
- **WHEN** a hybrid `search` runs
- **THEN** the dense leg ranks none of those chunks and the keyword leg can still return them

### Requirement: Reindex rebuilds the search index alongside the graph

The system SHALL, on `admin.reindex`, (re)build the search index in the same vault walk that rebuilds the graph index, so the two stay consistent from one pass, and SHALL embed every chunk before the reindex returns. The search index build MUST be idempotent (re-running yields the same index). The search index SHALL record that it is built with a marker naming the embedding model, its dimension and the index schema version; an index whose marker is absent or different SHALL be treated as cold. A cold index SHALL be built by the `search` verb or by the serve warm service, never by counting rows, and building it on a read SHALL NOT re-derive the graph.

#### Scenario: Reindex makes new content searchable

- **GIVEN** a vault with a newly added document not yet in the search index
- **WHEN** `admin.reindex` is run
- **THEN** a subsequent `search` for that document's content returns it

#### Scenario: Idempotent rebuild

- **WHEN** `admin.reindex` is run twice with no vault changes
- **THEN** the second run produces a search index equivalent to the first (same chunks, same retrievability)

#### Scenario: A cold search builds search only

- **GIVEN** a cold search index
- **WHEN** `search` is called
- **THEN** the search index is built and the graph is not rebuilt

#### Scenario: An empty vault builds once

- **GIVEN** a vault with nothing to index
- **WHEN** `search` is called twice
- **THEN** the index is built on the first call only

#### Scenario: A different model or dimension forces a rebuild

- **GIVEN** a search index whose built marker names a different model, dimension or schema version
- **WHEN** the index is next ensured
- **THEN** it is rebuilt

#### Scenario: Writes before the first search are searchable

- **GIVEN** a cold index, a file already on disk, and an entity created through a2kay
- **WHEN** the first `search` runs
- **THEN** both are returned

### Requirement: Incremental per-file search reindex

The system SHALL support updating the search index for a single file without rebuilding the whole index: replacing (or removing) only that file's chunks and marking the keyword index stale so the next keyword read reflects the change. An updated chunk SHALL be written without an embedding; embedding it is background work and MUST NOT run inside the write. A full rebuild (`admin.reindex`) remains available but MUST NOT be required to reflect a single-file change. While the index is cold, an incremental update SHALL do nothing, because the build reads the file from disk.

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
- **THEN** a keyword (BM25) search for that term returns the updated file

#### Scenario: A write never loads the model

- **GIVEN** a built search index and an embedding model that cannot load
- **WHEN** `entity.create` writes a new entity
- **THEN** the create succeeds, its chunks exist without embeddings, and a later embedding pass fills them

## ADDED Requirements

### Requirement: The search index warms in the background under serve

Under `serve`, the system SHALL run a search-warm service that builds a cold search index and then embeds every chunk that has no embedding, continuing for the process lifetime so chunks written later are embedded too. The service MUST NOT delay the MCP handshake: the serve lifespan SHALL NOT wait for it before accepting calls. It SHALL embed in small batches without holding the write guard while the model loads or vectors are computed, so writes interleave. On shutdown it SHALL finish any in-flight thread before the search store is closed.

#### Scenario: Serve is ready before the index is

- **WHEN** the serve lifespan starts on a vault with a cold search index
- **THEN** the lifespan yields before the index build has finished

#### Scenario: The warm service leaves a built, embedded index

- **GIVEN** the warm service has run on a cold vault
- **WHEN** it reaches an idle pass
- **THEN** the built marker is set, no chunk lacks an embedding, and the next `search` builds nothing

### Requirement: A cold search does not block other calls

A `search` that must build the index SHALL run the build off the event loop, under the write guard, in one database transaction, so concurrent calls keep being served and concurrent readers see either the previous index or the complete new one.

#### Scenario: Another verb completes during a cold build

- **GIVEN** a cold search index whose build is in progress
- **WHEN** a cheap read verb is called concurrently
- **THEN** it completes before the build does
