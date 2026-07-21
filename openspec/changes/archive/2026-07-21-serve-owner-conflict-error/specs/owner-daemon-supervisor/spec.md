## MODIFIED Requirements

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

## ADDED Requirements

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
