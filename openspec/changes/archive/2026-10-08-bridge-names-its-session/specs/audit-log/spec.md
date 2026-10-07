## ADDED Requirements

### Requirement: A bridged call is attributed to the client behind the bridge

On an MCP request carrying `X-A2kay-Client`, the principal resolver SHALL use that name in
`mcp:<client name>`; on one carrying `X-A2kay-Session`, `session_id` SHALL be that value. A history
commit made inside a call with a `session_id` SHALL carry the trailer `A2kay-Session: <session_id>`.

#### Scenario: A commit names its session

- **GIVEN** a call with principal `mcp:claude-code` and session `a1b2c3`
- **WHEN** it writes an entity
- **THEN** the commit carries `A2kay-Principal: mcp:claude-code` and `A2kay-Session: a1b2c3`
