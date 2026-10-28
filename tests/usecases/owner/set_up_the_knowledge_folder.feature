@owner @spec:vault-layout
Feature: Set up the knowledge folder
  The folder an agent session opens holds the vault and the hand-over queue, and the generated files around them
  (ADR 0046 §1). Setting it up is safe to repeat and never overwrites what the owner wrote.

  Background:
    Given an empty folder the owner works in

  Scenario: A new folder gets the vault and import folders and the generated files
    When the owner runs "a2kay knowledge ~/Knowledge"
    Then the exit code is "0"
    And the home holds "Knowledge/Vault"
    And the home holds "Knowledge/Import"
    And the home holds "Knowledge/AGENTS.md"
    And the home holds "Knowledge/CLAUDE.md"
    And the home holds "Knowledge/.mcp.json"
    And the home file "Knowledge/AGENTS.md" contains "Vault/"
    And the home file "Knowledge/AGENTS.md" contains "Import/"
    And the home file "Knowledge/CLAUDE.md" contains "Vault/"
    And the home file "Knowledge/.mcp.json" contains "X-A2kay-Token"

  Scenario: Running it again keeps what the owner wrote and refreshes only the managed region
    Given the owner runs "a2kay knowledge ~/Knowledge"
    And the owner puts the file "Knowledge/AGENTS.md" in the home containing:
      """
      My own rule: ask before deleting.
      """
    And the owner puts the file "Knowledge/.mcp.json" in the home containing:
      """
      {"mcpServers": {"other": {"type": "http", "url": "https://other.example.org/mcp/"}}}
      """
    When the owner runs "a2kay knowledge ~/Knowledge"
    Then the exit code is "0"
    And the home file "Knowledge/AGENTS.md" contains "My own rule: ask before deleting."
    And the home file "Knowledge/AGENTS.md" contains "Vault/"
    And the home file "Knowledge/.mcp.json" contains "other.example.org"
    And the home file "Knowledge/.mcp.json" contains "X-A2kay-Token"

  Scenario: A remote server gets the same folder without a vault
    When the owner runs "a2kay knowledge ~/Knowledge --server https://kay.example.org/mcp/ --token remote-secret"
    Then the exit code is "0"
    And the home holds "Knowledge/Import"
    And the home holds "Knowledge/AGENTS.md"
    And the home holds no "Knowledge/Vault"
    And the home file "Knowledge/.mcp.json" contains "https://kay.example.org/mcp/"
    And the home file "Knowledge/.mcp.json" contains "remote-secret"

  Scenario: A server address without its token is refused
    When the owner runs "a2kay knowledge ~/Knowledge --server https://kay.example.org/mcp/"
    Then the exit code is "1"
    And the output contains "--token"
    And the home holds no "Knowledge"
