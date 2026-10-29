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

  # Claude Code: a Read deny also blocks Edit and Write on the path; deny rules merge into the sandbox, and
  # `sandbox.filesystem.denyRead/denyWrite` hold at the OS level for every shell command. `//path` is absolute.
  Scenario: The folder denies agents the vault's files, in the file tools and in the shell
    When the owner runs "a2kay knowledge ~/Knowledge"
    Then the home file "Knowledge/.claude/settings.json" contains "Read(//"
    And the home file "Knowledge/.claude/settings.json" contains "Knowledge/Vault/**)"
    And the home file "Knowledge/.claude/settings.json" contains "Edit(//"
    And the home file "Knowledge/.claude/settings.json" contains "denyRead"
    And the home file "Knowledge/.claude/settings.json" contains "denyWrite"
    And the home file "Knowledge/.claude/settings.json" contains "Knowledge/Vault"

  Scenario: A refused read says which a2kay verb to use instead
    When the owner runs "a2kay knowledge ~/Knowledge"
    Then the home file "Knowledge/.claude/settings.json" contains "PreToolUse"
    And the home file "Knowledge/.claude/settings.json" contains "vault-guard"

  Scenario: The owner's own settings stay, and a repeat adds nothing twice
    Given the owner puts the file "Knowledge/.claude/settings.json" in the home containing:
      """
      {"permissions": {"deny": ["Bash(rm *)"], "allow": ["Read(./Import/**)"]}, "model": "opus"}
      """
    When the owner runs "a2kay knowledge ~/Knowledge"
    And the owner runs "a2kay knowledge ~/Knowledge"
    Then the home file "Knowledge/.claude/settings.json" contains "Bash(rm *)"
    And the home file "Knowledge/.claude/settings.json" contains "Read(./Import/**)"
    And the home file "Knowledge/.claude/settings.json" contains "opus"
    And the home file "Knowledge/.claude/settings.json" contains "Knowledge/Vault/**)"

  Scenario: A folder for a remote server has no vault here, so nothing is denied
    When the owner runs "a2kay knowledge ~/Knowledge --server https://kay.example.org/mcp/ --token remote-secret"
    Then the home holds no "Knowledge/.claude/settings.json"

  Scenario: Sessions opened anywhere else are covered when the owner asks for the user settings too
    Given the owner puts the file ".claude/settings.json" in the home containing:
      """
      {"theme": "dark", "permissions": {"deny": ["Bash(curl *)"]}}
      """
    When the owner runs "a2kay knowledge ~/Knowledge --user-settings"
    Then the output contains ".claude/settings.json"
    And the home file ".claude/settings.json" contains "dark"
    And the home file ".claude/settings.json" contains "Bash(curl *)"
    And the home file ".claude/settings.json" contains "Knowledge/Vault/**)"
    And the home file ".claude/settings.json" does not contain "enabled"
    And the home file "Knowledge/.claude/settings.json" contains "enabled"

  Scenario: Without the flag the user settings are never touched
    When the owner runs "a2kay knowledge ~/Knowledge"
    Then the home holds no ".claude/settings.json"
