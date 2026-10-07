## ADDED Requirements

### Requirement: The bridge names its client and keeps one session

`a2kay bridge` SHALL send on every request it forwards an `X-A2kay-Client` header holding the name
its stdio client gave in `initialize`, and an `X-A2kay-Session` header holding one id for the whole
run of that bridge process.

#### Scenario: Two writes through one bridge are one client and one session

- **GIVEN** a running server and a stdio client named `claude-code` behind one bridge
- **WHEN** the client creates two entities
- **THEN** both audit rows carry principal `mcp:claude-code` and the same session id
