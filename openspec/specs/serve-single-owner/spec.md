# serve-single-owner Specification

## Purpose
One always-on server per owner, shared by many sessions rather than one process per client. Each request carries its own audit principal, so a shared server still produces per-caller attribution, and a newer client refuses to attach to a stale server rather than silently running against out-of-date behavior.

## Requirements

### Requirement: Many sessions share one always-on server

At most one process SHALL own an instance's writable derived state at a time. Ownership SHALL be
an explicit lock: an exclusive `flock` on `owner.lock` in the instance's derived-data directory,
taken before any derived file is touched and held for the owner's lifetime. A second process
that asks to own the instance SHALL refuse with `OwnerConflictError` (code `owner_conflict`).
The operating system releases the lock when its holder exits, including by `kill -9`, so no
stale lock outlives a process. Within one process the lock is re-entrant.

That owner is a **long-lived server the user runs** — not a per-session subprocess — and
every client (Claude Code sessions, and later remote/hosted clients) **attaches to it
directly** rather than opening the derived files itself. Multiple concurrent sessions therefore
**share one server** instead of the second being refused.

A configured remote URL selects a remote server that the same clients attach directly (a
follow-on change), and no client ever relays through a second local daemon to reach another —
clients attach the owner directly. Auto-starting a server on demand is an optional follow-on;
in this change the user starts the server explicitly.

#### Scenario: Second local session attaches instead of refusing

- **GIVEN** one server already owns an instance (holds the owner lock and listens on its socket)
- **WHEN** a second session starts against the same instance
- **THEN** it attaches to the running server and opens no derived store of its own
- **AND** both sessions operate against the one server without a lock conflict

#### Scenario: No running server is a clear, actionable state

- **GIVEN** no server owns the instance
- **WHEN** a session tries to attach
- **THEN** it fails with a clear instruction to start the server — it does not silently become
  one, nor open the derived files itself

#### Scenario: A second server refuses

- **GIVEN** a process holding the owner lock of an instance
- **WHEN** another process starts `serve` on the same instance
- **THEN** it refuses with `OwnerConflictError` (code `owner_conflict`) before touching any derived file

#### Scenario: A killed owner leaves no lock

- **GIVEN** a process holding the owner lock is killed with `kill -9`
- **WHEN** another process asks to own the instance
- **THEN** it becomes the owner

### Requirement: A newer client refuses to attach to a stale server

Because the long-lived server can outlive a code change (`git pull`), a client SHALL compare
its own version against the server's advertised version (`serverInfo.version`) at attach time.
When the client is newer, it SHALL refuse to attach and SHALL direct the human to restart the
server, rather than silently running against old code or unilaterally killing a server that
other sessions are attached to. The version SHALL move only with a2kay's own source: its
orderable part counts the commits that change the `a2kay` package, and its sha names the last of
them, so a commit touching only docs, specs or the issue tracker leaves the version unchanged.

#### Scenario: Version skew is refused, not silently attached

- **GIVEN** a server running an older git sha than a newly attaching client
- **WHEN** the client performs the attach-time version handshake
- **THEN** it refuses to attach and reports the mismatch with a restart instruction

#### Scenario: A docs-only commit leaves the version alone

- **GIVEN** a checkout whose last commit changes no file under the `a2kay` package
- **WHEN** the build identity is read
- **THEN** it equals the identity at the commit before

### Requirement: Each request carries its own audit principal

With many clients on one server, the audit principal SHALL be resolved **per request**, not
fixed once per server process: `mcp:<client name>` from the calling MCP session, `job:<name>`
from a spoke lease, `cli` otherwise. The calling MCP session id SHALL be recorded beside it on
the audit entry, so two sessions of the same client stay distinguishable. Provenance
granularity SHALL NOT degrade to a single ambient principal when N clients share one server.

#### Scenario: Concurrent sessions are attributed distinctly

- **GIVEN** two sessions attached to one server performing audited writes
- **WHEN** the audit log is inspected
- **THEN** each row carries the principal of the client that made the call and the id of the
  session that made it

#### Scenario: Two sessions of one client differ by session id

- **GIVEN** two sessions of the client `claude-code` attached to one server
- **WHEN** each performs an audited write
- **THEN** both rows carry principal `mcp:claude-code` and different `session_id` values

### Requirement: A CLI read verb runs while another process owns the vault

When another process holds the owner lock, a CLI verb marked read or list SHALL run against the
owner's last committed state instead of refusing: the CLI opens the graph read-only, does not
run the start-up index pass, touches no derived file the owner manages, and appends no audit
line (audit-log: only the owner appends). A CLI verb that is not marked read or list SHALL
refuse with `OwnerConflictError`, as before. `admin sync` keeps asking the running server to sync.

#### Scenario: Doctor reads the graph while a server runs

- **GIVEN** a server owns a vault holding project "Acme Rollout"
- **WHEN** `a2kay graph doctor` and `a2kay admin locate --ref project/7` run from the CLI
- **THEN** both succeed against the server's graph

#### Scenario: A CLI write still refuses

- **GIVEN** a server owns the vault
- **WHEN** `a2kay entity create` runs from the CLI
- **THEN** it exits non-zero with the owner-conflict message and writes nothing
