@owner @spec:vault-history @spec:vault-sync @spec:no-duplicate-entities
Feature: Sync a read-only vault
  A server run with A2KAY_READ_ONLY=1 only reads: it takes in what the other machine wrote, and never writes or pushes a thing.

  Background:
    Given a fresh vault served over MCP, with its history in git
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And the vault's remote is shared with another machine

  Scenario: Work from the other machine is fast-forwarded in and can be found
    Given the owner sets "A2KAY_READ_ONLY" to "1" in the environment
    And another machine puts the file "Projects/12/README.md" in the vault containing:
      """
      ---
      title: Pier extension
      type: project
      id: "12"
      ---
      ## Plan
      Drive new piles.
      """
    When the owner runs "a2kay sync"
    Then the output field "merge" is "fast_forward"
    When the agent finds "piles"
    Then the first result is "project/12"

  Scenario: Both sides having moved on is refused, not merged, and nothing is pushed
    Given another machine puts the file "Projects/12/README.md" in the vault containing:
      """
      ---
      title: Pier extension
      type: project
      id: "12"
      ---
      ## Plan
      Drive new piles.
      """
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in June.\n"}
      """
    And the owner sets "A2KAY_READ_ONLY" to "1" in the environment
    When the owner runs "a2kay sync"
    Then the output field "state" is "blocked"
    And the remote lacks the latest local commit

  Scenario: A write is refused
    Given the owner sets "A2KAY_READ_ONLY" to "1" in the environment
    When the agent calls "create" with:
      """
      {"type": "project", "title": "Dock repair"}
      """
    Then the call is refused with "read_only"
