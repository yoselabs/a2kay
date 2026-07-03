## MODIFIED Requirements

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
- **THEN** the existing graph/search/audit indexes are reused (no forced full
  rebuild)
