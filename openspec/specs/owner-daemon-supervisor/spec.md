# owner-daemon-supervisor Specification

## Purpose
TBD - created by archiving change serve-owner-bridge. Update Purpose after archive.
## Requirements
### Requirement: The supervisor owns the shared daemon out-of-process

The supervisor SHALL run `a2kay serve --transport http` as a **child process**,
never in the supervisor's own process, so that a daemon crash or an
`OwnerConflictError` leaves the supervisor alive to report it. The supervisor SHALL
expose `start()`, `stop()`, `restart()`, and an observable `state`
(`idle`/`starting`/`up`/`down`/`skewed`/`stopping`).

#### Scenario: A daemon crash does not kill the supervisor

- **GIVEN** a running supervisor whose child daemon is `up`
- **WHEN** the child process exits unexpectedly
- **THEN** the supervisor transitions to `down` and remains running, with the exit
  reason available for the UI to surface

#### Scenario: A second owner is reported, not fatal

- **GIVEN** another process already owns the vault's single-writer lock
- **WHEN** the supervisor calls `start()`
- **THEN** the child's `OwnerConflictError` is caught and the supervisor settles in
  `down` with a "another owner already holds this vault" reason — it does not raise
  out of the supervisor

### Requirement: Health and version-skew reuse the shipped status path

The supervisor SHALL decide `up`/`down`/`skewed` using the same code the `a2kay
status` CLI uses (`net_transport.connect` + the per-instance token +
`serve_version.check_attach_version`), so there is exactly one notion of server
health. On a proven-newer client checkout the supervisor SHALL move to `skewed` and
SHALL NOT auto-restart the daemon.

#### Scenario: Newer checkout surfaces as skew, not silent

- **GIVEN** a daemon `up` on older committed code than the running checkout
- **WHEN** the supervisor's health poll runs
- **THEN** the state becomes `skewed` and Restart is offered; the daemon is left
  running (other sessions may be attached) until the human restarts it

### Requirement: Stop is a graceful, teardown-ordered shutdown

`stop()` SHALL signal the child so that serve's lifespan runs Invariant-D teardown
(on-serve services and the internal spoke stopped **before** the DuckDB handles
close) prior to process exit.

#### Scenario: Quit tears down in order

- **GIVEN** a daemon `up` with the file-watcher and job-trigger services running
- **WHEN** the supervisor `stop()`s (menu Quit)
- **THEN** the child shuts services + spoke down first, then closes the graph/audit/
  search DuckDB handles, then exits, and the supervisor goes `idle`

### Requirement: The app emits the canonical attach recipe

The supervisor SHALL produce, for its target instance, the exact `.mcp.json` entry a
client needs (`type: http`, the loopback URL with the configured port, and the
`X-A2kay-Token` header referencing the stable per-instance token). The menu-bar shell
SHALL expose this as "Copy .mcp.json snippet".

#### Scenario: Copied snippet attaches without hand-editing

- **GIVEN** a supervisor targeting the default instance on port 8000
- **WHEN** the snippet is generated
- **THEN** it is a valid `mcpServers.a2kay` http entry whose URL and token match the
  running daemon, such that pasting it into `.mcp.json` attaches a new session with
  no further edits

### Requirement: The core wheel does not depend on the desktop shell

`rumps` and the `briefcase` bundle config SHALL NOT be runtime dependencies of the
a2kay core wheel; they SHALL be a desktop-only extra so `a2kay serve` and the verb
CLI install and run without any GUI toolkit present.

#### Scenario: Headless install stays GUI-free

- **GIVEN** a plain `uv sync` of a2kay without the desktop extra
- **WHEN** `a2kay serve --transport http` is run
- **THEN** it starts with no `rumps`/PyObjC import, and the supervisor module's
  GUI-free logic is importable and testable on its own

