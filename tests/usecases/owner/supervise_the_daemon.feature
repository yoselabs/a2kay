@owner @spec:owner-daemon-supervisor @spec:serve-single-owner
Feature: Supervise the daemon
  The menu-bar supervisor runs the server as a child, heals a crash, and shows the owner
  what state it is in. The child and the clock are fakes; the menu is its state view.

  Scenario: The supervisor starts the server and respawns it after a crash
    Given a supervised server that comes up
    When the owner starts the server from the menu bar
    Then the menu bar field "status_line" contains "up"
    When the server process dies
    And the supervisor checks the server once
    Then the menu bar field "status_line" contains "up"
    And the server start count is "2"

  @known_bug:a2kay-dpp3
  Scenario: A server that lost the vault to another owner is shown, never respawned
    Given a supervised server that comes up
    When the owner starts the server from the menu bar
    And the server process exits because another owner holds the vault
    And the supervisor checks the server once
    And the supervisor checks the server once
    Then the menu bar field "status_line" contains "conflict"
    And the menu bar field "status_line" contains "quit it, then Restart"
    And the menu bar field "restart_enabled" is "true"
    And the server start count is "1"

  Scenario: A crash loop stops after its budget and is tried again in the next window
    Given a supervised server that dies on every start
    When the owner starts the server from the menu bar
    And the supervisor checks the server every second for 40 seconds
    Then the menu bar field "status_line" contains "down"
    And the menu bar field "status_line" contains "restart budget exhausted"
    And the server start count is "6"
    When the clock moves on "1m"
    And the supervisor checks the server once
    Then the server start count is "7"

  Scenario: A live server that stops answering is marked unresponsive and left running
    Given a supervised server that comes up
    When the owner starts the server from the menu bar
    And the server stops answering
    And the supervisor checks the server once
    Then the menu bar field "status_line" contains "unresponsive"
    And the menu bar field "status_line" contains "not answering"
    And the menu bar field "restart_enabled" is "true"
    And the server start count is "1"

  Scenario: Starting again never spawns over a live server
    Given a supervised server that comes up
    When the owner starts the server from the menu bar
    And the owner starts the server from the menu bar
    Then the server start count is "1"
