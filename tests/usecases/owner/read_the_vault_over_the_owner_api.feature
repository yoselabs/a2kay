@owner @net @subprocess @spec:serve-single-owner @spec:owner-web-ui
Feature: Read the vault over the server's owner API
  The owner's web UI (ADR 0078) reads through one local HTTP/JSON surface that calls the same
  read verbs an agent does. It takes the server token, and it never writes: v1 is read-only.

  Background:
    Given an empty folder the owner works in
    And the owner runs "a2kay init"
    And the vault is served over HTTP from this process
    And the agent connects as client "pier-desk" through "http"
    And the agent calls "create" with:
      """
      {"type": "project", "title": "Harbor migration", "id": "7", "body": "Notes on Harbor migration.\n"}
      """

  Scenario: The owner's browser reads an entity and finds it
    When the owner's browser asks for "entity_read" over the server's API with the token:
      """
      {"ref": "project/7"}
      """
    Then the server status is "200"
    And the result field "title" is "Harbor migration"
    When the owner's browser asks for "graph_query" over the server's API with the token:
      """
      {"type": "project"}
      """
    Then the server status is "200"
    And the result field "items.0.ref" is "project/7"

  Scenario: A caller without the token is refused
    When the owner's browser asks for "entity_read" over the server's API with no token:
      """
      {"ref": "project/7"}
      """
    Then the server status is "401"

  Scenario: A verb that writes is not on the API
    When the owner's browser asks for "entity_create" over the server's API with the token:
      """
      {"type": "project", "title": "Not allowed", "id": "8"}
      """
    Then the server status is "404"
    And "project/8" does not exist
