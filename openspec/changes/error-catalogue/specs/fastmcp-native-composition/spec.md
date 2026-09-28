## MODIFIED Requirements

### Requirement: The migration preserves the four load-bearing surfaces

The migration SHALL preserve four surfaces that a plain FastMCP composition would
otherwise silently drop: the `jobsdk` public contract, agent-facing error-envelope
shapes, tool-call telemetry, and `serve_services` lifecycle ordering. Each SHALL be
covered by a snapshot/behaviour test. The error-envelope surface is envelope v2
(`{code, message, hint, retryable, details, envelope_version: "2"}`, self-correcting-errors);
its snapshot is the v2 key set plus the frozen code table, replacing the pre-swap v1
snapshot.

#### Scenario: Vault jobs keep working across the spoke swap

- **GIVEN** a vault job written against the pre-migration `jobsdk` ctx
- **WHEN** the spoke transport is swapped to MCP-over-UDS behind `LoopbackCtx`
- **THEN** the job runs unchanged, or — if it targets an incompatible a2kay version —
  fails with a clear versioned message, never a raw wire error

#### Scenario: Error envelopes keep their shape

- **GIVEN** the agent-facing envelope v2 snapshot
- **WHEN** typed errors are mapped onto native `ToolResult(is_error=True)`
- **THEN** every envelope has exactly the keys `code`, `message`, `hint`, `retryable`,
  `details` and `envelope_version`, with `envelope_version` equal to `"2"`
- **AND** its `code` is in the catalogue, so skill self-correction branches on `code`

#### Scenario: Telemetry does not go dark at the serve flip

- **GIVEN** the tool-call telemetry snapshot
- **WHEN** the MCP serve entrypoint flips to the FastMCP path
- **THEN** the same change installs a logging middleware and the telemetry shape still holds

#### Scenario: Shutdown order is preserved

- **GIVEN** `serve_services` (job-trigger + fs-watcher) running under the FastMCP lifespan
- **WHEN** the server shuts down
- **THEN** watchers/triggers stop before the DuckDB handle closes — no write-guard/
  closed-handle race
