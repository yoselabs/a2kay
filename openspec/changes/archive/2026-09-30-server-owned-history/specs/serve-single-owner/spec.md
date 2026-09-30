## MODIFIED Requirements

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
