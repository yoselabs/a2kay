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

### Requirement: A CLI verb runs through the server that owns the vault

A server that owns the vault SHALL serve every verb, CLI-only verbs included, on a CLI endpoint:
MCP over loopback TCP on an ephemeral port, each tool named `<router>_<verb>`, gated by a token
held in a 0600 `cli.token` file in the instance's derived folder and distinct from the agent
token. The server SHALL write the endpoint's URL to `cli.url` in that folder once it is bound
and SHALL remove the file when it stops. A call made through this endpoint SHALL be attributed
to principal `cli` because of the endpoint it arrived through; a client name sent on the agent
endpoint SHALL never yield `cli`.

When another process owns the vault, a CLI verb SHALL be called through that endpoint, reads
and writes alike, and SHALL print the same result and exit with the same code it would running
as the owner. A CLI whose build is newer than the server's SHALL refuse to call it and SHALL
say to restart the server. When the owner holds the lock but has not written `cli.url` yet,
the CLI SHALL wait for it up to a minute, then say the server is starting and to retry.

The CLI SHALL decide from `cli.url` before it opens anything: when the file names an endpoint
that answers, the verb SHALL be called there without loading the vault's ontology, opening its
stores or importing the server's code, and a call that does little work SHALL return within half a
second on a current machine. A `cli.url` whose endpoint refuses the connection while the owner lock
is free was left by a stopped server: the CLI SHALL run as the owner. The rule SHALL hold inside
the owning process too, so a CLI called from the server's own process goes through its endpoint.

#### Scenario: A CLI write goes through the server

- **GIVEN** a server owns a vault
- **WHEN** `a2kay entity create --type project --id 8 --title "Zephyr Pilot"` runs from the CLI
- **THEN** it exits zero, the entity is in the vault and committed, and the server's audit log
  holds one `entity.create` line by principal `cli`

#### Scenario: Doctor reads the graph while a server runs

- **GIVEN** a server owns a vault holding project "Acme Rollout"
- **WHEN** `a2kay graph doctor` and `a2kay admin locate --ref project/7` run from the CLI
- **THEN** both succeed against the server's graph

#### Scenario: An agent cannot claim the CLI principal

- **GIVEN** a server owning a vault
- **WHEN** an MCP client named `a2kay-cli` calls `create` on the agent endpoint
- **THEN** the audit line's principal is `mcp:a2kay-cli`, not `cli`

#### Scenario: A CLI read beside a server is fast

- **GIVEN** a server owns a vault
- **WHEN** `a2kay admin history_status` runs from the CLI
- **THEN** it prints the server's answer and exits zero within half a second
- **AND** the CLI process never loaded the ontology or opened a store

#### Scenario: A stale endpoint file is passed over

- **GIVEN** a vault whose `cli.url` was left by a server that stopped, and no owner
- **WHEN** a CLI verb runs
- **THEN** it runs as the owner and exits as it would with no file there

#### Scenario: Inside the owning process, the CLI still goes through the endpoint

- **GIVEN** a process that owns a vault and serves its CLI endpoint
- **WHEN** that same process runs a CLI write
- **THEN** the write arrives through the endpoint, attributed to principal `cli`
