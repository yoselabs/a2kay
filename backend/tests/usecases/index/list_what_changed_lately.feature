@owner @net @subprocess @spec:graph-index @spec:owner-web-ui
Feature: List what changed lately
  The owner's web UI shows the newest entities and edits across every kind (ADR 0103), told
  apart as new or changed. It asks the server's owner API for `graph_recent`, a read that is
  not on the agent's eight tools.

  Background:
    Given an empty folder the owner works in
    And the owner runs "a2kay init"
    And the vault is served over HTTP from this process
    And the agent connects as client "pier-desk" through "http"
    And the agent calls "create" with:
      """
      {"type": "person", "title": "Robin Vale", "id": "robin"}
      """
    And the agent calls "create" with:
      """
      {"type": "project", "title": "Harbor migration", "id": "7", "body": "Move the harbor.\n"}
      """
    And the clock moves on "1h"
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "Move the harbor, then the cranes.\n"}
      """
    And the clock moves on "1h"
    And the agent calls "create" with:
      """
      {"type": "decision", "title": "Keep the old cranes", "id": "1", "parent": "project/7", "body": "Keep them.\n", "fields": {"status": "accepted", "date": "2026-06-02", "decided_by": "person/robin", "source_lost": "fixture"}}
      """

  Scenario: The newest entities and edits come first, told apart as new or changed
    When the owner's browser asks for "graph_recent" over the server's API:
      """
      {"limit": 3}
      """
    Then the server status is "200"
    And the result field "items.*.ref" is "decision/1, project/7, person/robin"
    And the result field "items.0.change" is "new"
    And the result field "items.1.change" is "changed"
    And the result field "items.2.change" is "new"

  Scenario: One kind only
    When the owner's browser asks for "graph_recent" over the server's API:
      """
      {"type": "project"}
      """
    Then the server status is "200"
    And the result field "items.*.ref" is "project/7"

  Scenario: One day, or a range of days, narrows the list by when each was last written
    When the owner's browser asks for "graph_recent" over the server's API:
      """
      {"since": "2000-01-01", "until": "2000-12-31"}
      """
    Then the server status is "200"
    And the result field "items.*.ref" is ""
    When the owner's browser asks for "graph_recent" over the server's API:
      """
      {"since": "2000-01-01", "type": "project"}
      """
    Then the server status is "200"
    And the result field "items.*.ref" is "project/7"
    When the owner's browser asks for "graph_recent" over the server's API:
      """
      {"since": "next tuesday"}
      """
    Then the server status is "400"
