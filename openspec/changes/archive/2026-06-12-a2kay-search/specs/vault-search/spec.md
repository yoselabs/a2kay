## ADDED Requirements

### Requirement: Agent-facing hybrid search verb

The system SHALL expose a `search` verb (slug `search`) on the agent surfaces (MCP/API/CLI) with the signature `search(query, limit=8, scope?)`. It SHALL perform hybrid retrieval — keyword (BM25) and dense semantic (vector cosine) — fused into a single ranking, and return a page of hits. Each hit MUST include `node_uri`, `kind`, `file`, `line`, `snippet`, and `score`, so a caller can find-then-read and join the hit to the graph.

#### Scenario: Hybrid search returns the canonical document first

- **GIVEN** a vault indexed for search containing a document about optimistic concurrency
- **WHEN** `search(query="optimistic concurrency if_version")` is called
- **THEN** the top hit's `file` is that document and the hit carries its `node_uri`, `line`, and a `score`

#### Scenario: Exact-term query is served by the keyword leg

- **GIVEN** an indexed vault
- **WHEN** `search` is called with a rare exact token that appears verbatim in one chunk
- **THEN** that chunk appears in the results (BM25 leg contributes it even if the dense leg ranks it low)

### Requirement: Native, self-contained search index

The system SHALL compute embeddings locally (a bundled transformer model) and store the search index in the same derived-data DuckDB as the graph, using a vector index (HNSW, cosine) for the dense leg and a full-text index (BM25) for the keyword leg. Search MUST NOT require any external process, host configuration, network access at query time, or embedding API. The bundled embedding model and the required DuckDB extensions MUST be loadable offline; if either asset is missing the system SHALL fail loud with a clear message rather than attempt a network fetch.

#### Scenario: Search works with no network and no external service

- **GIVEN** a built search index and no network access
- **WHEN** `search(query=...)` is called
- **THEN** results are returned using only the in-process model and the local DuckDB index

#### Scenario: Missing bundled asset fails loud

- **GIVEN** the embedding model weights or a required DuckDB extension is absent
- **WHEN** the search index build or a query runs
- **THEN** the system raises a clear, typed error naming the missing asset (no silent network download)

### Requirement: Search-joinable index entries

The system SHALL chunk markdown into retrievable units, skipping `*.distilled.md` overlays, and record for each chunk the source `file`, starting `line`, and owning `node_uri`. A search hit SHALL be joinable to its graph node via `node_uri`, so callers can fetch backlinks/containment for a result.

#### Scenario: A hit resolves to a graph node

- **GIVEN** an indexed entity that exists as a graph node
- **WHEN** a `search` result references one of its chunks
- **THEN** the hit's `node_uri` matches that entity's graph node URI

#### Scenario: Distilled overlays are not searchable

- **GIVEN** a vault containing a `*.distilled.md` overlay
- **WHEN** the search index is built
- **THEN** no chunk originates from the distilled overlay

### Requirement: Reindex rebuilds the search index alongside the graph

The system SHALL, on `admin.reindex`, (re)build the search index in the same vault walk that rebuilds the graph index, so the two stay consistent from one pass. The search index build MUST be idempotent (re-running yields the same index). To keep cold start fast, the system MAY defer the first search-index build until the first `search` call when the index is empty.

#### Scenario: Reindex makes new content searchable

- **GIVEN** a vault with a newly added document not yet in the search index
- **WHEN** `admin.reindex` is run
- **THEN** a subsequent `search` for that document's content returns it

#### Scenario: Idempotent rebuild

- **WHEN** `admin.reindex` is run twice with no vault changes
- **THEN** the second run produces a search index equivalent to the first (same chunks, same retrievability)
