## ADDED Requirements

### Requirement: A bridged call waits out a server restart

A call the bridge forwards while the server refuses connections SHALL be retried until the server
accepts one, for up to 60 seconds, and then sent; past that the call fails as before. A failure
other than a refused connection (a refused token, a tool error) SHALL be returned at once. Because
the bridge opens a server session per request, a client SHALL need no reconnect after a restart.

#### Scenario: A call during a restart goes through

- **GIVEN** a bridged client that has made a call
- **WHEN** the server stops, the client calls a tool, and the server starts again 1.5 s later
- **THEN** the call returns the tool's result, not an error
