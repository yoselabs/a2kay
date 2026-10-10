# client-bridge Specification

## Purpose
Lets an MCP client that can only launch a stdio command use the running a2kay server: `a2kay token --header-json` hands a client its token header, and the bridge relays MCP between stdio and the server, starting the server when it is down and waiting out a restart.

## Requirements

### Requirement: The token prints as a client header

`a2kay token --header-json` SHALL print one JSON object, `{"X-A2kay-Token": "<token>"}`, holding
the instance's agent token (minted on first use, as `a2kay token`), and nothing else on stdout.
`--instance` SHALL select the instance; the working directory SHALL NOT change the result.

#### Scenario: Header JSON from any folder

- **GIVEN** an instance whose token file exists
- **WHEN** `a2kay token --header-json` runs in an unrelated folder
- **THEN** stdout is a JSON object whose only key is `X-A2kay-Token` and whose value is that token

### Requirement: The bridge relays MCP between stdio and the running server

`a2kay bridge` SHALL serve MCP over stdio and forward every request to the instance's server at
`http://<host>:<port>/mcp/` with the instance's token header, so a stdio client sees the server's
tools and gets the server's answers. It SHALL open no vault and take no lock. stdout SHALL carry
only the MCP protocol; diagnostics go to stderr.

#### Scenario: A stdio client uses the server through the bridge

- **GIVEN** a running server with an entity in its vault
- **WHEN** a stdio MCP client starts `a2kay bridge` for that server, lists tools and reads the entity
- **THEN** the tools are the server's and the read returns the entity

### Requirement: The bridge starts the server when it is down

When the server does not answer, `a2kay bridge` SHALL ask launchd to start the instance's login
item if launchd has it loaded, then wait up to `--wait` seconds (default 180) for the server to
answer, and relay once it does. When the server still does not answer, or no login item is
loaded, it SHALL exit non-zero with a message on stderr naming the command that starts the server.

#### Scenario: Down with a login item

- **GIVEN** the server does not answer and the instance's login item is loaded
- **WHEN** the bridge starts
- **THEN** it asks launchd to start that login item and relays once the server answers

#### Scenario: Down without a login item

- **GIVEN** the server does not answer and no login item is loaded for the instance
- **WHEN** the bridge starts
- **THEN** it exits non-zero, stdout is empty, and stderr names `a2kay owner-login-item install`

### Requirement: The bridge names its client and keeps one session

`a2kay bridge` SHALL send on every request it forwards an `X-A2kay-Client` header holding the name
its stdio client gave in `initialize`, and an `X-A2kay-Session` header holding one id for the whole
run of that bridge process.

#### Scenario: Two writes through one bridge are one client and one session

- **GIVEN** a running server and a stdio client named `claude-code` behind one bridge
- **WHEN** the client creates two entities
- **THEN** both audit rows carry principal `mcp:claude-code` and the same session id

### Requirement: A bridged call waits out a server restart

A call the bridge forwards while the server refuses connections SHALL be retried until the server
accepts one, for up to 60 seconds, and then sent; past that the call fails as before. A failure
other than a refused connection (a refused token, a tool error) SHALL be returned at once. Because
the bridge opens a server session per request, a client SHALL need no reconnect after a restart.

#### Scenario: A call during a restart goes through

- **GIVEN** a bridged client that has made a call
- **WHEN** the server stops, the client calls a tool, and the server starts again 1.5 s later
- **THEN** the call returns the tool's result, not an error

### Requirement: The bridge's relay is the shelf's

`a2kay bridge` SHALL relay through the shelf package `mcp-bridge`, passing the server token, the
bridge's session id and the stdio client's name as per-request headers. a2kay SHALL keep no relay
code of its own: starting the server and naming the session stay a2kay's.

#### Scenario: The bridge behaves as before

- **WHEN** a client calls a tool through `a2kay bridge`, including during a server restart
- **THEN** the call returns the tool's result, attributed to the bridge's one session and the client's name
