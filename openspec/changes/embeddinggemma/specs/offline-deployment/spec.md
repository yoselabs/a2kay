## MODIFIED Requirements

### Requirement: All ML and extension assets load offline

The system SHALL load every asset required for search and conversion — the embedding model (`embeddinggemma-300m` as the GGUF file `embeddinggemma-300M-Q8_0.gguf` from `ggml-org/embeddinggemma-300M-GGUF`), the rerank model (`BAAI/bge-reranker-v2-m3`), the `sqlite-vec` SQLite extension (shipped in its Python wheel), and the document-conversion models — from baked, on-disk locations with no network access. The image build SHALL bake these assets and SHALL check that `sqlite-vec` loads into the image's `sqlite3`; the runtime SHALL NOT attempt a network fetch for them. The keyword index is FTS5, compiled into SQLite: no DuckDB extension is a search asset, and neither `fts` nor `vss` SHALL be baked for search.

#### Scenario: Search and conversion work with no network

- **GIVEN** a running container with no outbound network
- **WHEN** `search` is called and a document is converted
- **THEN** both succeed using only baked, on-disk assets

#### Scenario: The vss extension is not part of the offline bundle

- **GIVEN** the image build bakes the offline assets
- **WHEN** the asset set is enumerated
- **THEN** it checks `sqlite-vec` loads and installs no DuckDB `fts` or `vss` extension
