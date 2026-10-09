## ADDED Requirements

### Requirement: The bridge's relay is the shelf's

`a2kay bridge` SHALL relay through the shelf package `mcp-bridge`, passing the server token, the
bridge's session id and the stdio client's name as per-request headers. a2kay SHALL keep no relay
code of its own: starting the server and naming the session stay a2kay's.

#### Scenario: The bridge behaves as before

- **WHEN** a client calls a tool through `a2kay bridge`, including during a server restart
- **THEN** the call returns the tool's result, attributed to the bridge's one session and the client's name
