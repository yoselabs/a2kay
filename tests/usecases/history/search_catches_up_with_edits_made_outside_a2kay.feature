@owner @spec:surface-reconciler @spec:vault-search @spec:graph-index
Feature: Search catches up with edits made outside a2kay
  A file changed in an editor or by a pull, with the server down or running, is found by its new text.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """

  @bug:a2kay-i777
  Scenario: A file edited while no server ran is found by its new text after boot
    When the server stops
    And the owner puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "7"
      ---
      ## Plan
      Dredge the channel first.
      """
    And the server starts
    And the agent finds "dredge"
    Then the first result is "project/7"
    When the agent reads "project/7"
    Then the section text does not contain "Move the harbor."

  @bug:a2kay-n9x
  Scenario: A file edited while the server runs is found by its new text once the watcher picks it up
    When the owner puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "7"
      ---
      ## Plan
      Dredge the channel first.
      """
    And the background file watcher runs once
    And the agent finds "dredge"
    Then the first result is "project/7"
    When the agent reads "project/7"
    Then the section text contains "Dredge the channel first."

  Scenario: A file deleted while no server ran leaves search and the graph
    When the server stops
    And the vault file "Projects/7/README.md" is deleted
    And the server starts
    And the agent finds "harbor"
    Then nothing is found
    When the agent reads "project/7"
    Then the call is refused with "not_found"
