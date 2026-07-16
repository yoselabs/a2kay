## ADDED Requirements

### Requirement: Many sessions share one always-on server

At most one process SHALL own an instance's writable derived state (the DuckDB sidecars) at a
time. That owner is a **long-lived server the user runs** — not a per-session subprocess — and
every client (Claude Code sessions, and later remote/hosted clients) **attaches to it
directly** rather than opening the DuckDB files itself. Multiple concurrent sessions therefore
**share one server** instead of the second being refused. The bare refusal specified by
`serve-owner-conflict-error` remains the behavior only until this always-on server exists, and
is superseded by it.

The single-owner invariant is preserved **by construction**: exactly one server process opens
the DuckDB sidecars read-write, and clients hold no DuckDB connection of their own, so two
processes never open the DuckDB files concurrently — no election, gate, or race to arbitrate.

A configured remote URL selects a remote server that the same clients attach directly (a
follow-on change), and no client ever relays through a second local daemon to reach another —
clients attach the owner directly. Auto-starting a server on demand is an optional follow-on;
in this change the user starts the server explicitly.

#### Scenario: Second local session attaches instead of refusing

- **GIVEN** one server already owns an instance (holds the DuckDB locks and listens on its socket)
- **WHEN** a second session starts against the same instance
- **THEN** it attaches to the running server and opens no DuckDB of its own
- **AND** both sessions operate against the one server without a lock conflict

#### Scenario: No running server is a clear, actionable state

- **GIVEN** no server owns the instance
- **WHEN** a session tries to attach
- **THEN** it fails with a clear instruction to start the server — it does not silently become
  one, nor open the DuckDB files itself

### Requirement: A newer client refuses to attach to a stale server

Because the long-lived server can outlive a code change (`git pull`), a client SHALL compare
its own version against the server's advertised version (`serverInfo.version`) at attach time.
When the client is newer, it SHALL refuse to attach and SHALL direct the human to restart the
server, rather than silently running against old code or unilaterally killing a server that
other sessions are attached to.

#### Scenario: Version skew is refused, not silently attached

- **GIVEN** a server running an older git sha than a newly attaching client
- **WHEN** the client performs the attach-time version handshake
- **THEN** it refuses to attach and reports the mismatch with a restart instruction

### Requirement: Each request carries its own audit principal

With many clients on one server, the audit principal SHALL be resolved **per request** from
the calling MCP session identity, not fixed once per server process. Provenance granularity
SHALL NOT degrade to a single ambient principal when N clients share one server.

#### Scenario: Concurrent sessions are attributed distinctly

- **GIVEN** two sessions attached to one server performing audited writes
- **WHEN** the audit log is inspected
- **THEN** each row carries the principal of the session that made the call

## REMOVED Requirements

### Requirement: A second owner is refused with a clear, expected message

**Reason**: Superseded by the always-on server. A second session now **attaches** to the one
owning server instead of being refused, so the bare-refusal behavior (and its "second session
refuses cleanly" / "unrelated startup failures keep their real error" scenarios) no longer
describes the system. The refusal stopgap (`serve-owner-conflict-error`) existed only until
this change landed; unrelated-boot-error legibility is retained by the owner server's own boot
path, not by a distinct refuse-a-second-owner requirement.
