# offline-deployment Specification

## MODIFIED Requirements

### Requirement: All ML and extension assets load offline

The system SHALL load every asset required for search and conversion — the embedding model, the DuckDB `fts` extension, and the document-conversion models — from baked, on-disk locations with no network access. The image build SHALL bake these assets; the runtime SHALL NOT attempt a network fetch for them. The `vss` extension SHALL NOT be baked or required: vector search ranks by `array_cosine_similarity` (a core DuckDB function) with no HNSW index, so `vss` is unused at runtime and is not an offline asset.

#### Scenario: Search and conversion work with no network

- **GIVEN** a running container with no outbound network
- **WHEN** `search` is called and a document is converted
- **THEN** both succeed using only baked, on-disk assets

#### Scenario: The vss extension is not part of the offline bundle

- **GIVEN** the image build bakes the offline assets
- **WHEN** the asset set is enumerated
- **THEN** it includes the `fts` extension and excludes `vss`
