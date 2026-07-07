# vault-search Specification

## MODIFIED Requirements

### Requirement: Native, self-contained search index

The system SHALL compute embeddings locally (a bundled transformer model) and store the search index in the same derived-data DuckDB as the graph, ranking the dense leg by `array_cosine_similarity` (a core DuckDB function, no HNSW index) and the keyword leg by a full-text index (BM25, the `fts` extension). Search MUST NOT require any external process, host configuration, network access at query time, or embedding API. The bundled embedding model and the `fts` extension MUST be loadable offline; if either asset is missing the system SHALL fail loud with a clear message rather than attempt a network fetch.

#### Scenario: Search works with no network and no external service

- **GIVEN** a built search index and no network access
- **WHEN** `search(query=...)` is called
- **THEN** results are returned using only the in-process model and the local DuckDB index
