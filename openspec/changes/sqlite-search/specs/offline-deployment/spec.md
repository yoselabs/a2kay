## MODIFIED Requirements

### Requirement: All ML and extension assets load offline

The system SHALL load every asset required for search and conversion — the embedding model, the `sqlite-vec` SQLite extension (shipped in its Python wheel), and the document-conversion models — from baked, on-disk locations with no network access. The image build SHALL bake these assets and SHALL check that `sqlite-vec` loads into the image's `sqlite3`; the runtime SHALL NOT attempt a network fetch for them. The keyword index is FTS5, compiled into SQLite: no DuckDB extension is a search asset, and neither `fts` nor `vss` SHALL be baked for search.

#### Scenario: Search and conversion work with no network

- **GIVEN** a running container with no outbound network
- **WHEN** `search` is called and a document is converted
- **THEN** both succeed using only baked, on-disk assets

#### Scenario: The vss extension is not part of the offline bundle

- **GIVEN** the image build bakes the offline assets
- **WHEN** the asset set is enumerated
- **THEN** it checks `sqlite-vec` loads and installs no DuckDB `fts` or `vss` extension

### Requirement: Missing baked asset fails loud at build or startup

The system SHALL fail loud — a clear, typed error naming the missing asset — when a required baked asset (embedding model, the `sqlite-vec` extension, or conversion model) is absent or cannot load, rather than silently degrading or attempting a runtime download.

#### Scenario: Build smoke catches a missing asset

- **GIVEN** the embedding model was not baked, or `sqlite-vec` cannot load into the image's `sqlite3`
- **WHEN** the offline-load smoke runs (at build or startup)
- **THEN** it raises a typed error identifying the missing asset
