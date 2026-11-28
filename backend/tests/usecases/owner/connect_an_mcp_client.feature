@owner @net @subprocess @spec:client-bridge @spec:serve-single-owner @spec:discovery-handshake
Feature: Connect an MCP client to the running server
  The owner hands a client a config snippet; a client that can only start a
  program reaches the server through `a2kay bridge`. `$PORT` is the server's port.

  Background:
    Given an empty folder the owner works in
    And the owner runs "a2kay init"

  Scenario: A client started through the bridge works under its own name
    Given the vault is served over HTTP from this process
    When the owner runs "a2kay snippet --port $PORT"
    Then the output contains "/mcp/"
    And the output does not contain "Token"
    When the agent connects as client "pier-desk" through "a2kay bridge --port $PORT"
    And the agent calls "create" with:
      """
      {"type": "project", "title": "Harbor migration", "id": "7", "body": "Notes on Harbor migration.\n"}
      """
    And the owner runs "a2kay admin audit_log --verb entity.create"
    Then the output contains "mcp:pier-desk"
    And the output does not contain "error"

  @bug:a2kay-6x01.6 @spec:asks
  Scenario: Through the bridge the open asks are counted once, not on every call
    Given the vault is served over HTTP from this process
    And the agent connects as client "pier-desk" through "a2kay bridge --port $PORT"
    When the agent calls "create" with:
      """
      {"type": "ask", "title": "Which project is scan.pdf about?", "fields": {"asked_by": "usecase", "options": ["Harbor migration", "Dock rebuild"]}}
      """
    Then the result field "notices" contains "1 open ask"
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "notices" has 0 items
    When the agent calls "read" with:
      """
      {"ref": "ask/1"}
      """
    Then the result field "notices" has 0 items

  # ADR 0066 (amended 2026-11-10): no token; the network or the gateway's login is the boundary.
  Scenario: A caller needs no token, and a host the server does not answer to is refused
    Given the owner sets "A2KAY_ALLOWED_HOSTS" to "kay-box" in the environment
    And the vault is served over HTTP from this process
    When a caller reaches the server
    Then the server status is "200"
    When a caller reaches the server as host "rebind.example"
    Then the server status is "421"
    When a caller reaches the server as host "kay-box:$PORT"
    Then the server status is "200"

  # The CLI endpoint carries every operator verb (ontology, trust, export): a rebound page must not reach it.
  Scenario: The CLI endpoint refuses a host and a browser origin it does not answer to
    Given the vault is served over HTTP from this process
    When a caller reaches the CLI endpoint
    Then the server status is "200"
    When a caller reaches the CLI endpoint as host "rebind.example"
    Then the server status is "421"
    When a caller reaches the CLI endpoint from origin "https://evil.example"
    Then the server status is "403"

  Scenario: With no server and no login item the bridge exits and names the fix
    Given a fake "launchctl" on the path that exits 3
    When the owner runs "a2kay bridge --port $PORT --wait 1"
    Then the exit code is "1"
    And the output contains "no login item starts one"
    And the output contains "a2kay owner-login-item install --vault"

  Scenario: With the login item loaded but the server down the bridge starts it, then gives up
    Given a fake "launchctl" on the path that exits 0
    When the owner runs "a2kay bridge --port $PORT --wait 1"
    Then the exit code is "1"
    And the fake "launchctl" log contains "kickstart"
    And the output contains "did not answer within 1s of starting it"

  Scenario: Status with no server says how to start one
    When the owner runs "a2kay status --port $PORT"
    Then the exit code is "1"
    And the output contains "no server reachable"
    And the output contains "a2kay serve --transport http --port"

  Scenario: Status reads the vault it is given, not only the current folder
    When the owner runs "a2kay status --vault . --port $PORT"
    Then the output contains "this a2kay reads"
    When the owner runs "a2kay status --vault harbor --port $PORT"
    Then the output contains "vault format not recorded"

  Scenario: From another folder the owner's commands reach the server of the vault A2KAY_VAULT names
    Given the owner works in another folder, with A2KAY_VAULT naming the vault
    And the vault is served over HTTP from this process
    When the owner runs "a2kay status --port $PORT"
    Then the exit code is "0"
    And the output contains "server up"
    And the output does not contain "not recorded"
    When the owner runs "a2kay entity create --type project --id 9 --title 'Pier survey' --body 'The pier survey.'"
    Then the exit code is "0"
    When the owner runs "a2kay sync"
    Then the exit code is "0"
    When the owner runs "a2kay admin audit_log --verb entity.create"
    Then the output field "0.principal" is "cli"

  Scenario: From another folder with no server running the owner's commands open the vault A2KAY_VAULT names
    Given the owner works in another folder, with A2KAY_VAULT naming the vault
    When the owner runs "a2kay entity create --type project --id 9 --title 'Pier survey' --body 'The pier survey.'"
    Then the exit code is "0"
    When the owner runs "a2kay entity read --ref project/9"
    Then the output contains "Pier survey"
    When the owner runs "a2kay status --port $PORT"
    Then the output contains "no server reachable"
    And the output does not contain "not recorded"

  @pending
  Scenario: A client newer than the running server is told to restart it
    Given the vault is served over HTTP
    And a commit changing "src/a2kay/serve.py" lands in the a2kay checkout after the server started
    When the owner runs "a2kay status --port $PORT"
    Then the exit code is "1"
    And the output contains "Restart the a2kay server"

  @pending @bug:a2kay-c26
  Scenario: A commit that changes no code is not a version skew
    Given the vault is served over HTTP
    And a commit changing "docs/notes.md" lands in the a2kay checkout after the server started
    When the owner runs "a2kay status --port $PORT"
    Then the exit code is "0"
    And the output contains "server up"

  @bug:a2kay-1k99
  Scenario: serve --help lists the serve options and starts no server
    When the owner runs "a2kay serve --port $PORT --help"
    Then the exit code is "0"
    And the output contains "--transport"
    And the output contains "--vault"
    When the owner runs "a2kay status --port $PORT"
    Then the output does not contain "server up"

  @bug:a2kay-1k99
  Scenario Outline: Every owner command prints its options for --help and refuses a flag it does not know
    When the owner runs "a2kay <command> --help"
    Then the exit code is "0"
    And the output contains "usage: a2kay <command>"
    When the owner runs "a2kay <command> <args> --no-such-flag"
    Then the exit code is "2"
    And the output contains "--no-such-flag"

    Examples:
      | command          | args   |
      | serve            |        |
      | bridge           |        |
      | snippet          |        |
      | status           |        |
      | owner-login-item | status |
