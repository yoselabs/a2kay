## ADDED Requirements

### Requirement: A second owner is refused with a clear, expected message

At most one process SHALL own an instance's writable derived state (the DuckDB sidecars)
at a time. When a `serve` process starts against an instance whose writable state is
already owned by another live process, it SHALL detect the ownership conflict (the DuckDB
write lock is held) and **exit with a clear, human-readable message that names the
vault/instance and states that only one session is supported at a time until multi-session
serving lands** — rather than surfacing an opaque transport error (`-32000`) or an
unhandled traceback.

The conflict detection SHALL be specific to the lock-held condition: any other startup
failure (missing/corrupt derived file, permission error, misconfiguration) SHALL retain
its own real error and SHALL NOT be reported as an ownership conflict.

This requirement provides legibility only; it does not permit a second session to operate.
The connect-or-start behavior that lets many sessions share one owner is specified by the
local-owner bridge and supersedes the refusal.

#### Scenario: Second session refuses cleanly instead of crashing

- **GIVEN** one process is already serving an instance (holding its DuckDB write lock)
- **WHEN** a second `serve` process starts against the same instance
- **THEN** it exits with a message naming the vault/instance and stating that only one
  session is supported until multi-session lands
- **AND** it does not surface an opaque `-32000` or an unhandled traceback

#### Scenario: Unrelated startup failures keep their real error

- **GIVEN** no other process owns the instance
- **WHEN** `serve` boot fails for an unrelated reason (e.g. a corrupt derived file)
- **THEN** the failure is reported with its own real error, not as an ownership conflict
