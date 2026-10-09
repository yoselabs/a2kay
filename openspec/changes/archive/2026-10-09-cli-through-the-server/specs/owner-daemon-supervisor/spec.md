## MODIFIED Requirements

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

