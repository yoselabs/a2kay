## ADDED Requirements

### Requirement: The menu bar shows history alerts

The supervisor's health read SHALL include the daemon's history state (`ok`, `pending`,
`offline`, `auth`, `diverged`, `degraded`) and its open alerts (`refused`, `auth`, `diverged`,
`degraded`, and `offline` once commits have stayed unpushed for more than 24 hours). The
menu-bar model SHALL show an alert as a distinct status line naming the state and the operator
action (`a2kay admin history status`), and SHALL keep the daemon glyph for daemon health. A
history alert SHALL NOT change the daemon state and SHALL NOT trigger a restart.

#### Scenario: A diverged history is visible from the menu

- **GIVEN** a daemon `up` whose history is `diverged`
- **WHEN** the menu model is built
- **THEN** it carries a history line naming `diverged` and `a2kay admin history status`
- **AND** the daemon state stays `up`

#### Scenario: A healthy history adds no line

- **GIVEN** a daemon `up` whose history is `ok` with no open alert
- **WHEN** the menu model is built
- **THEN** it carries no history line

#### Scenario: A short outage stays quiet

- **GIVEN** a daemon whose history is `offline` with commits unpushed for one hour
- **WHEN** the menu model is built
- **THEN** it carries no history alert line
