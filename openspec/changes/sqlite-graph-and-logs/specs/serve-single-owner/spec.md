## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: A CLI read verb runs while another process owns the vault

When another process holds the owner lock, a CLI verb marked read or list SHALL run against the
owner's last committed state instead of refusing: the CLI opens the graph read-only, does not
run the start-up index pass, and touches no derived file the owner manages. A CLI verb that is
not marked read or list SHALL refuse with `OwnerConflictError`, as before. `admin sync` keeps
asking the running server to sync.

#### Scenario: Doctor reads the graph while a server runs

- **GIVEN** a server owns a vault holding project "Acme Rollout"
- **WHEN** `a2kay graph doctor` and `a2kay admin locate --ref project/7` run from the CLI
- **THEN** both succeed against the server's graph

#### Scenario: A CLI write still refuses

- **GIVEN** a server owns the vault
- **WHEN** `a2kay entity create` runs from the CLI
- **THEN** it exits non-zero with the owner-conflict message and writes nothing
