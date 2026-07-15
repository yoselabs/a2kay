## MODIFIED Requirements

### Requirement: A second owner is refused with a clear, expected message

At most one process SHALL own an instance's writable derived state (the DuckDB sidecars) at
a time. In **local mode**, a `serve` process that finds an instance already owned SHALL
**attach to the existing owner and proxy to it** (connect-or-start), so multiple sessions
share one owner instead of being refused. The bare refusal specified by
`serve-owner-conflict-error` remains the behavior only until this connect-or-start path
exists, and is superseded by it.

The single-owner invariant is preserved by an **atomic ownership acquisition**: a process
becomes owner only by taking the ownership gate (a file lock), then opening all DuckDB
sidecars read-write (confirm-or-abort), then binding the rendezvous socket, then writing its
pidfile — and never by two processes opening the DuckDB files concurrently. A stale
rendezvous socket SHALL be reclaimed only while holding the ownership gate.

#### Scenario: Second local session attaches instead of refusing

- **GIVEN** one process already owns an instance (holds the gate, DuckDB locks, and socket)
- **WHEN** a second `serve` process starts against the same instance in local mode
- **THEN** it connects to the existing owner and proxies to it
- **AND** both sessions operate against the one owner without a lock conflict

#### Scenario: First session starts the owner on demand

- **GIVEN** no process owns the instance
- **WHEN** a `serve` process starts in local mode
- **THEN** it acquires the gate, opens the sidecars, binds the socket, and becomes a
  detached owner that outlives the session that started it
- **AND** a concurrent starter that loses the race proxies to the winner rather than
  opening the DuckDB files itself

## ADDED Requirements

### Requirement: The owner exits when idle and is detectably alive

An on-demand local owner SHALL terminate a bounded time after its last client detaches, and
SHALL expose a liveness signal so a wedged owner is detectable as dead rather than silently
holding the DuckDB locks. An owner that never exits reconstitutes the single-session lockout
behind a parentless daemon; idle-shutdown and liveness are therefore required, not optional.

#### Scenario: Idle owner shuts down

- **GIVEN** an on-demand owner with no remaining attached clients
- **WHEN** the idle delay elapses
- **THEN** the owner releases the DuckDB locks and exits, so a later session can start fresh

### Requirement: A newer client refuses to proxy into a stale owner

Because the on-demand owner can outlive a code change (`git pull`), a client SHALL compare
its own version against the owner's advertised version (`serverInfo.version`) at attach time.
When the client is newer, it SHALL refuse to proxy into the stale owner and SHALL direct the
human to restart, rather than silently running against old code or unilaterally killing an
owner that other sessions are attached to.

#### Scenario: Version skew is refused, not silently proxied

- **GIVEN** an owner running an older git sha than a newly attaching client
- **WHEN** the client performs the attach-time version handshake
- **THEN** it refuses to proxy and reports the mismatch with a restart instruction

### Requirement: Server mode attaches a configured endpoint

When a remote endpoint URL is configured for an instance, clients SHALL attach that URL
directly and SHALL NOT start a local owner or proxy shim. The **presence of a configured
URL selects server mode**; its absence selects local (connect-or-start) mode.

#### Scenario: Configured URL means attach, not spawn

- **GIVEN** an instance configured with a remote endpoint URL
- **WHEN** a client connects
- **THEN** it attaches the URL directly and starts no local owner

### Requirement: Each request carries its own audit principal

With many clients on one owner, the audit principal SHALL be resolved **per request** from
the calling MCP session identity, not fixed once per owner process. Provenance granularity
SHALL NOT degrade to a single ambient principal when N clients share one owner.

#### Scenario: Concurrent sessions are attributed distinctly

- **GIVEN** two sessions attached to one owner performing audited writes
- **WHEN** the audit log is inspected
- **THEN** each row carries the principal of the session that made the call
