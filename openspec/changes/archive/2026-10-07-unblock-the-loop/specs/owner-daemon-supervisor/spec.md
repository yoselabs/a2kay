## MODIFIED Requirements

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
