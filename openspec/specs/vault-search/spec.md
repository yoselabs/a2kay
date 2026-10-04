# vault-search Specification

## Purpose
Agent-facing hybrid search over the vault — lexical and vector in one verb — backed by a native, self-contained index that needs no external service. Index entries are search-joinable, so a search result can be joined against the graph rather than being a dead end. Reindex rebuilds search alongside the graph, per-file incremental reindex keeps it fresh on a2kay writes, and vector search does not depend on a persisted HNSW index. The embedding backend is substrate and lives in the neutral `anyembed` package, surfacing its `(model_id, dim)` state so a dimension change is detectable rather than silently wrong.

## Requirements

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

### Requirement: Native, self-contained search index

The system SHALL compute embeddings locally (a bundled transformer model) and store the search index in the same derived-data DuckDB as the graph, ranking the dense leg by `array_cosine_similarity` (a core DuckDB function, no HNSW index) and the keyword leg by a full-text index (BM25, the `fts` extension). Search MUST NOT require any external process, host configuration, network access at query time, or embedding API. The bundled embedding model and the `fts` extension MUST be loadable offline; if either asset is missing the system SHALL fail loud with a clear message rather than attempt a network fetch.

#### Scenario: Search works with no network and no external service

- **GIVEN** a built search index and no network access
- **WHEN** `search(query=...)` is called
- **THEN** results are returned using only the in-process model and the local DuckDB index

### Requirement: Search-joinable index entries

The system SHALL chunk each entity into retrievable units, skipping `*.distilled.md` overlays and
any file under a top-level `Archive/` folder, and record for each chunk the source `file`, starting
`line`, and owning `node_uri`. In addition to **body** chunks, the system SHALL index selected
**frontmatter** as its own chunks:

- **one chunk per reified `statement`** — its text is the statement's `content`, and its
  `node_uri` is the statement node's URI computed from files via `statement_uri(subject_uri,
  content)` (the same function the graph indexer uses), so a statement hit joins to the graph's
  reified statement node;
- **the entity's `title` and each `alias`** — indexed as chunk text carrying the entity's own
  `node_uri`, so identity strings are keyword- and vector-matchable.

The statement-frontmatter parse SHALL be shared with the graph indexer (one parse rule, not two).
A search hit SHALL be joinable to its graph node via `node_uri`, so callers can fetch
backlinks/containment for a result. These frontmatter chunks SHALL be produced on both the full
rebuild and the incremental per-file update path, so an a2kay-written entity's statements are
immediately searchable.

#### Scenario: A hit resolves to a graph node

- **GIVEN** an indexed entity that exists as a graph node
- **WHEN** a `search` result references one of its body chunks
- **THEN** the hit's `node_uri` matches that entity's graph node URI

#### Scenario: Statement content is searchable and joins to its statement node

- **GIVEN** an entity whose frontmatter carries a statement with `content` "Robin's employer is Acme"
- **WHEN** the search index is built and `search(query="Robin employer Acme")` is called
- **THEN** a hit is returned whose `node_uri` equals `statement_uri(<entity node_uri>, "Robin's employer is Acme")`

#### Scenario: Title and aliases are searchable

- **GIVEN** a company entity with `title: Acme` and `aliases: ["Acme Co", "AC"]`
- **WHEN** the search index is built
- **THEN** a query for `Acme Co` returns that entity via a frontmatter chunk carrying the entity's node_uri

#### Scenario: Distilled overlays are not searchable

- **GIVEN** a vault containing a `*.distilled.md` overlay
- **WHEN** the search index is built
- **THEN** no chunk originates from the distilled overlay

#### Scenario: Archive content is not searchable

- **GIVEN** a Markdown file under a top-level `Archive/` folder
- **WHEN** the search index is built
- **THEN** no chunk originates from it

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

### Requirement: Search index stays fresh on a2kay writes

The system SHALL keep the search index consistent with the vault for writes performed through a2kay's own verbs: each `entity.create`, `entity.update`, `entity.delete`, and `entity.move` SHALL incrementally update the search index for the file(s) it touched, so an agent's own edits are immediately searchable without a full reindex. (Out-of-band edits remain a reconcile/reindex concern.)

#### Scenario: A created entity is immediately searchable

- **WHEN** `entity.create` writes a new entity with distinctive content
- **THEN** a subsequent `search` for that content returns the new entity without a manual reindex

#### Scenario: A deleted entity stops appearing in search

- **WHEN** `entity.delete` removes an entity
- **THEN** a subsequent `search` for its former content no longer returns it

#### Scenario: A moved entity is searchable at its new path

- **WHEN** `entity.move` relocates an entity
- **THEN** a subsequent `search` returns it at its new path and not the old one

### Requirement: Vector search does not depend on a persisted HNSW index

The search index SHALL rank vector similarity by a direct cosine scan and SHALL NOT create, persist,
or depend on an HNSW index, and SHALL NOT enable DuckDB's experimental HNSW persistence. This avoids
building and persisting an index that the query path (which orders by cosine similarity descending)
cannot use, together with its documented crash-corruption risk on unclean shutdown.

#### Scenario: a built index contains no HNSW index

- **WHEN** the search index is built
- **THEN** no HNSW index exists on the chunk table

#### Scenario: vector search still returns ranked results

- **WHEN** a vector query runs against the built index
- **THEN** it returns chunks ranked by cosine similarity, without relying on an HNSW index

### Requirement: the embedding backend lives in the substrate-neutral anyembed package

The local embedding mechanism SHALL live in the `anyembed` package (an `Embedder` interface + a
`LocalEmbedder` transformers/BGE backend), which SHALL NOT depend on a2kay, a2kit, or a2effect and
SHALL own the heavy embedding dependencies (`torch`, `transformers`, `numpy`). a2kay SHALL consume it
through a seam that owns the model *choice* (`MODEL_NAME`/`EMBED_DIM`/the BGE query prefix) and
translates `anyembed`'s `AnyEmbedError` into a2kay's `SearchAssetMissingError` (fail loud on a missing
baked model, never a request-path download).

#### Scenario: the package carries no host coupling and owns the heavy deps

- **WHEN** the `anyembed` package source is inspected
- **THEN** it imports no `a2kay`, `a2kit`, or `a2effect` module
- **AND** `torch`/`transformers`/`numpy` are declared by the package, not by a2kay

#### Scenario: a2kay translates a missing model at the seam

- **WHEN** the baked embedding model cannot be loaded offline
- **THEN** `anyembed` raises `AnyEmbedError`
- **AND** a2kay's `embed_documents`/`embed_query` surface it as `SearchAssetMissingError`

### Requirement: the embedder surfaces its (model_id, dim) state

The embedder SHALL surface its model identity and vector dimension as `(model_id, dim)`. The search
index schema (`FLOAT[EMBED_DIM]`) SHALL derive from this dimension, so a change of model or dimension
is a detectable, rebuild-triggering change rather than a silent mixing of incompatible vectors.

#### Scenario: dimension drives the index schema

- **WHEN** the search index is built
- **THEN** the vector column width equals the embedder's `dim`
- **AND** the embedded document and query vectors are that same length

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
