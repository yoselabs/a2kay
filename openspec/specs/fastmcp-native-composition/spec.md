# fastmcp-native-composition Specification

## Purpose
a2kay composes its MCP server directly on `fastmcp.FastMCP`, with no `a2kit.App` and no import of any `a2kit` module in `src/a2kay`. `build_components()` stays the single composition root. Substrate that came from the framework is promoted to the shelf rather than forked, leaving a2kay holding only domain, policy, and wiring — and the migration preserves the four load-bearing surfaces so consumers see no change.

## Requirements

### Requirement: a2kay composes on FastMCP with no a2kit dependency

a2kay SHALL compose its MCP server directly on `fastmcp.FastMCP`, with no
`a2kit.App` and no import of any `a2kit` module in `src/a2kay`. `build_components()`
SHALL remain the single composition root; no other module SHALL construct a store,
service, or server.

#### Scenario: The server builds without a2kit

- **GIVEN** a2kay's serve entrypoint
- **WHEN** the MCP server is constructed
- **THEN** its composition root is a `fastmcp.FastMCP` instance built from
  `build_components()`, and no `a2kit` symbol is imported anywhere under `src/a2kay`

#### Scenario: The fitness function holds

- **GIVEN** the migration is complete
- **WHEN** `src/a2kay` is scanned for `a2kit` imports
- **THEN** none are found, and a2kit is absent from `pyproject.toml` and the `Makefile`

#### Scenario: One composition root

- **GIVEN** a test that inspects where stores/services are constructed
- **WHEN** it scans `src/a2kay`
- **THEN** only `build_components()` constructs them — a second wiring site fails the test

### Requirement: Substantial substrate promotes to the shelf; a2kay keeps only domain, policy, and wiring

Every substantial substrate concern a2kay moves off a2kit SHALL move to the **shelf**,
not inline into a2kay. a2kay SHALL retain only its own domain (verbs, stores), its policy
(the a2kay-specific middlewares), and its ~120-line composition wiring. Shelf packages
created here SHALL be pre-1.0 and co-developed via the path override until a second
consumer validates their shape.

#### Scenario: A substantial concern lands in the shelf, not a2kay

- **GIVEN** a substrate concern moved off a2kit that is more than trivial (the wire format,
  the MCP result middleware, logging telemetry, the UDS transport, the error base)
- **WHEN** the decomposition is applied
- **THEN** it is a shelf package (`lean-wire`/`page-tsv`/`mcp-result-wire`/`scoped-log`/
  `uds-transport`/`a2effect`), not an a2kay module

#### Scenario: Only a2kay policy and wiring stay thin

- **GIVEN** the migrated a2kay
- **WHEN** its non-domain code is inspected
- **THEN** only policy middlewares (contamination guard, principal→leases bridge,
  error→`ToolResult`) and `build_components()` wiring remain in a2kay — the DI container is
  dropped (a pattern, not a package), and no substantial substrate is inlined

#### Scenario: The consumer-conditional wire format cannot drift

- **GIVEN** the `page-tsv` shelf package owns the whole wire format (codec + render)
- **WHEN** a consumer needs consumer-specific output (`llm`/`code`/`machine`)
- **THEN** it passes `consumer` as a parameter to one shelf implementation — the format is
  never split across a package and an app, so two implementations cannot diverge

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

### Requirement: Tool names are derived per surface

A verb SHALL have one name per surface, derived from its router and its leaf in one place:

- MCP (agent-facing): the leaf alone (`read`, `attachment`, `intro`).
- CLI (operator): `a2kay <router> <leaf>` (`a2kay entity read`, `a2kay admin locate`).
- Internal job spoke: `<router>_<leaf>` (`entity_read`, `graph_query`), unchanged, because the
  job SDK addresses verbs across routers and the spoke is not agent-facing.

A verb MAY declare an MCP name different from its leaf; that override SHALL change the MCP name
only, never the CLI or spoke name. Every surface SHALL return the same response model for the
same verb.

#### Scenario: One verb, three names

- **WHEN** the entity router's `read` verb is mounted on every surface
- **THEN** it is `read` on MCP, `a2kay entity read` on the CLI, and `entity_read` on the spoke

#### Scenario: A job and an agent get the same model

- **GIVEN** a bundled job calling `ctx.read` over the spoke and an agent calling `read` over MCP for the same entity
- **WHEN** both results are compared
- **THEN** they carry the same fields with the same values
