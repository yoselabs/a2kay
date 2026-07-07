# vault-search Specification

## ADDED Requirements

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
