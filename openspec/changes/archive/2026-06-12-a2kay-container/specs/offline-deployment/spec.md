## ADDED Requirements

### Requirement: Serves MCP over HTTP as a container

The system SHALL be runnable as a self-contained container that serves its MCP surface over HTTP, with the vault and the derived data provided as mounted volumes. The container MUST start the server without any interactive setup.

#### Scenario: Container serves the MCP over HTTP

- **WHEN** the image is run with a vault volume mounted at the working directory
- **THEN** it serves the a2kay MCP over HTTP on the configured port and lists the agent tools (including `search`)

#### Scenario: Derived data persists across restarts

- **GIVEN** the derived-data volume holds a built index
- **WHEN** the container is restarted
- **THEN** the existing graph/search/audit indexes are reused (no forced full rebuild)

### Requirement: All ML and extension assets load offline

The system SHALL load every asset required for search and conversion — the embedding model, the DuckDB `vss` and `fts` extensions, and the document-conversion models — from baked, on-disk locations with no network access. The image build SHALL bake these assets; the runtime SHALL NOT attempt a network fetch for them.

#### Scenario: Search and conversion work with no network

- **GIVEN** a running container with no outbound network
- **WHEN** `search` is called and a document is converted
- **THEN** both succeed using only baked, on-disk assets

### Requirement: Missing baked asset fails loud at build or startup

The system SHALL fail loud — a clear, typed error naming the missing asset — when a required baked asset (embedding model, DuckDB extension, or conversion model) is absent, rather than silently degrading or attempting a runtime download.

#### Scenario: Build smoke catches a missing asset

- **GIVEN** the embedding model or a DuckDB extension was not baked
- **WHEN** the offline-load smoke runs (at build or startup)
- **THEN** it raises a typed error identifying the missing asset
