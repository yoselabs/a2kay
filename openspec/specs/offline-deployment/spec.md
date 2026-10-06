# offline-deployment Specification

## Purpose
Running a2kay as a container serving MCP over HTTP with no network at run time: every ML and extension asset is baked into the image and loads offline. A missing baked asset fails loud at build or startup rather than silently degrading at first use, so an image that starts is an image that works.

## Requirements

### Requirement: Serves MCP over HTTP as a container

The system SHALL be runnable as a self-contained container that serves its
surfaces over HTTP, with the vault and the derived data provided as mounted
volumes. Over `--transport http` the server SHALL multiplex the **MCP surface
under `/mcp`** and the **REST API surface under `/api`** (a2kit 0.44 reconciled
`serve`); a single surface MAY be selected with `--select 'surface=mcp'`. The
container MAY additionally expose a2kit's internal spoke via `--internal-uds PATH`
for first-party jobs. The container MUST start the server without any interactive
setup.

#### Scenario: Container serves MCP and API over HTTP

- **WHEN** the image is run over `--transport http` with a vault volume mounted at
  the working directory
- **THEN** it serves the a2kay MCP under `/mcp` (listing the agent tools, including
  `search`) and the REST API under `/api`

#### Scenario: A single surface can be selected

- **WHEN** the container is run with `--select 'surface=mcp'`
- **THEN** only the MCP surface is served

#### Scenario: Derived data persists across restarts

- **GIVEN** the derived-data volume holds a built index
- **WHEN** the container is restarted
- **THEN** the existing graph/search/audit indexes are reused (no forced full rebuild)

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

### Requirement: Missing baked asset fails loud at build or startup

The system SHALL fail loud — a clear, typed error naming the missing asset — when a required baked asset (embedding model, the `sqlite-vec` extension, or conversion model) is absent or cannot load, rather than silently degrading or attempting a runtime download.

#### Scenario: Build smoke catches a missing asset

- **GIVEN** the embedding model was not baked, or `sqlite-vec` cannot load into the image's `sqlite3`
- **WHEN** the offline-load smoke runs (at build or startup)
- **THEN** it raises a typed error identifying the missing asset
