# owner-daemon-supervisor Specification

## Purpose
The shared a2kay daemon on an owner's machine is owned out-of-process by a supervisor rather than by whatever session happened to start it. The supervisor self-heals a crashed daemon, stops gracefully in teardown order, and reuses the shipped status path for health and version-skew checks; the app emits the canonical attach recipe so a client knows how to connect. The core wheel does not depend on the desktop shell, so a headless install stays headless.

## Requirements

### Requirement: The supervisor owns the shared daemon out-of-process

The supervisor SHALL run `a2kay serve --transport http` as a **child process**,
never in the supervisor's own process, so that a daemon crash or an
`OwnerConflictError` leaves the supervisor alive to report it. The supervisor SHALL
expose `start()`, `stop()`, `restart()`, and an observable `state`
(`idle`/`starting`/`up`/`down`/`skewed`/`conflict`/`stopping`). The `conflict` state
SHALL be reached when the child exits because another process already holds the
vault's single-writer lock, and it is a **terminal** state for the auto-supervision
loop (see "The supervisor self-heals a crashed daemon").

#### Scenario: A daemon crash does not kill the supervisor

- **GIVEN** a running supervisor whose child daemon is `up`
- **WHEN** the child process exits unexpectedly
- **THEN** the supervisor transitions to `down` and remains running, with the exit
  reason available for the UI to surface

#### Scenario: A second owner is reported, not fatal

- **GIVEN** another process already owns the vault's single-writer lock
- **WHEN** the supervisor calls `start()`
- **THEN** the child's `OwnerConflictError` is caught and the supervisor settles in
  `conflict` with a "another owner already holds this vault" reason — it does not
  raise out of the supervisor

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

### Requirement: The supervisor self-heals a crashed daemon

The supervisor SHALL expose a `supervise()` step (called by the menu-bar timer in
place of a bare health poll) that, on a child which has exited for a **recoverable**
reason (crash, kill, or startup timeout — NOT owner-conflict and NOT version-skew),
automatically respawns it. Respawns SHALL be rate-limited by capped exponential
backoff and bounded by a restart budget over a rolling window; on exhausting the
budget the supervisor SHALL settle `down` with a "restart budget exhausted" reason
rather than respawning indefinitely. A daemon that becomes `up` SHALL reset the
backoff and budget. The `conflict` and `skewed` states SHALL NOT be auto-restarted
by `supervise()` — they require a human action (quit the other owner, or a
deliberate Restart). `supervise()` SHALL NOT respawn from within `poll_once()`, which
remains a side-effect-free health read.

A child whose process is alive but whose health probe fails, after startup, SHALL be
`unresponsive`, never `down`. The supervisor SHALL NEVER respawn an `unresponsive`
child: it returns to `up` when a probe answers, or becomes `down` when the process
exits, and only then do the respawn rules above apply. `start()` SHALL NOT spawn while
the previous child's process is alive, and the daemon log SHALL be rotated only when a
child is actually spawned. The menu bar SHALL show `unresponsive` as its own state, not
as `down`, and keep Restart available.

#### Scenario: A crashed daemon is brought back automatically

- **GIVEN** a supervised daemon that was `up` and whose child then exits from a crash
- **WHEN** the supervision step runs and the backoff has elapsed
- **THEN** the supervisor respawns the child and, once it probes healthy, returns to
  `up` without any human interaction

#### Scenario: A crash-loop is bounded, not stormed

- **GIVEN** a child that exits again on every respawn
- **WHEN** the supervision step runs repeatedly
- **THEN** respawns are spaced by increasing backoff and stop after the restart
  budget for the window is spent, leaving the supervisor `down` with a legible
  "restart budget exhausted" reason instead of respawning forever

#### Scenario: An owner-conflict is never auto-restarted

- **GIVEN** the supervisor is in `conflict` because another process owns the vault
- **WHEN** the supervision step runs
- **THEN** the supervisor stays in `conflict` and does NOT respawn a child (a respawn
  could not win the lock); recovery waits for the human to quit the other owner

#### Scenario: A live child that stops answering is not respawned

- **GIVEN** a supervised daemon that was `up`, whose child is still running
- **WHEN** its health probe times out and the supervision step runs repeatedly
- **THEN** the supervisor is `unresponsive` with the probe's reason
- **AND** no second child is spawned and `daemon.log` is not rotated

#### Scenario: An unresponsive child that answers again is up

- **GIVEN** the supervisor is `unresponsive`
- **WHEN** the child's probe answers healthy on the next supervision step
- **THEN** the supervisor is `up` and the restart budget is reset

#### Scenario: An unresponsive child that exits is respawned

- **GIVEN** the supervisor is `unresponsive`
- **WHEN** the child process then exits from a crash and the supervision step runs
- **THEN** the supervisor is `down` and respawns the child under the usual backoff

#### Scenario: Start never spawns over a live child

- **GIVEN** a child process that is alive while the supervisor's state says `down`
- **WHEN** `start()` is called
- **THEN** no process is spawned and `daemon.log` is not rotated

### Requirement: The menu bar shows history alerts and offers Sync now

The supervisor's health read SHALL include the daemon's history state (`ok`, `pending`,
`offline`, `auth`, `conflict`, `blocked`, `degraded`) and its open alerts (`refused`, `auth`,
`conflict`, `blocked`, `degraded`, and `offline` once commits have stayed unpushed for more
than 24 hours). The menu-bar model SHALL show an alert as a distinct status line naming the
state and what to do, and SHALL keep the daemon glyph for daemon health. A history alert SHALL
NOT change the daemon state and SHALL NOT trigger a restart. The menu SHALL carry a "Sync now"
item, enabled while the daemon is `up`, that asks the server to sync at once.

#### Scenario: A merge conflict is visible from the menu

- **GIVEN** a daemon `up` whose history is `conflict`
- **WHEN** the menu model is built
- **THEN** it carries a history line saying the knowledge base is locked by a merge conflict
  and to run `a2kay sync` after resolving it
- **AND** the daemon state stays `up`

#### Scenario: Sync now asks the running server

- **GIVEN** a daemon `up`
- **WHEN** the owner picks "Sync now"
- **THEN** the menu bar calls the server's `admin sync` through its CLI endpoint and the server syncs at once

#### Scenario: A healthy history adds no line

- **GIVEN** a daemon `up` whose history is `ok` with no open alert
- **WHEN** the menu model is built
- **THEN** it carries no history line

#### Scenario: A short outage stays quiet

- **GIVEN** a daemon whose history is `offline` with commits unpushed for one hour
- **WHEN** the menu model is built
- **THEN** it carries no history alert line

### Requirement: The menu stays responsive while the daemon starts

The menu-bar app SHALL run the supervisor's blocking calls (start, supervise, restart) off the main thread, one at a time, and SHALL paint the menu from the daemon's state on every tick; Quit SHALL work while a start is in progress.

#### Scenario: A cold index does not freeze the menu
- **GIVEN** a vault whose serve child takes minutes to come up
- **THEN** the menu shows `starting…` at once, and Quit stops the child and exits

#### Scenario: Calls do not pile up
- **GIVEN** a start still running
- **WHEN** the tick asks to supervise
- **THEN** that supervise is dropped, not queued behind the start

### Requirement: The menu shows the vault and the inbox

The menu-bar model SHALL carry a line naming the vault folder the daemon serves and a line naming
the inbox folder (`A2KAY_INBOX_DIR`), or saying the inbox is off when none is set. Paths under the
home folder SHALL be shown with `~`. Picking either line SHALL open that folder in Finder.

#### Scenario: Vault and inbox shown

- **GIVEN** a daemon serving `~/Documents/Knowledge` with inbox `~/Documents/Drop/Inbox`
- **WHEN** the menu model is built
- **THEN** it carries `Vault: ~/Documents/Knowledge` and `Inbox: ~/Documents/Drop/Inbox`

#### Scenario: No inbox

- **GIVEN** no inbox folder is set
- **WHEN** the menu model is built
- **THEN** it carries `Inbox: off`

### Requirement: The menu shows which clients can reach a2kay

The menu-bar model SHALL carry one line per client — Claude Code, Claude Desktop, OpenCode — each
`✓ connected`, `not connected` or `not installed`. A client is installed when its program is
found: Claude Code's `claude` on `PATH` or in `~/.local/bin`; Claude Desktop's `Claude.app` in
`/Applications` or `~/Applications`; OpenCode's `opencode` on `PATH` or in `~/.opencode/bin`. It is
connected when its config has an `a2kay` server: `mcpServers` in `~/.claude.json` (user scope) for
Claude Code; `mcpServers` in Claude Desktop's `claude_desktop_config.json`; `mcp` in
`~/.config/opencode/opencode.json` for OpenCode. An unreadable config SHALL read as not connected.

#### Scenario: One client of each state

- **GIVEN** Claude Code installed with an `a2kay` entry, Claude Desktop installed without one,
  and no OpenCode
- **WHEN** the client lines are built
- **THEN** they read `Claude Code ✓ connected`, `Claude Desktop not connected`, `OpenCode not installed`

### Requirement: A stale server has its own line

When the daemon is `skewed` (the server runs older code than is installed), the menu-bar model
SHALL carry the line `Code changed since start — Restart to load`, keep the ⇡ glyph and enable
Restart; the status line SHALL NOT carry the skew reason. In every other state there SHALL be no
such line.

#### Scenario: Skewed

- **GIVEN** a `skewed` daemon
- **WHEN** the menu model is built
- **THEN** it carries the stale-server line and Restart is enabled
