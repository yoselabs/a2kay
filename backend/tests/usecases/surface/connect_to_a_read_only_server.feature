@agent @spec:mcp-surface @spec:no-duplicate-entities
Feature: Connect to a read-only server
  A server run with A2KAY_READ_ONLY=1 offers no write tool and says nothing of writing.

  Background:
    Given the owner sets "A2KAY_READ_ONLY" to "1" in the environment
    And a fresh vault served over MCP

  Scenario: The tool list has no write tool
    Then the tool list field "find" is set
    And the tool list field "read" is set
    And the tool list field "create" is not set
    And the tool list field "update" is not set
    And the tool list field "delete" is not set
    And the tool list field "feedback" is not set

  Scenario: The instructions do not send an agent to write
    When the agent inspects connection instructions
    Then the result field "instructions" contains "find"
    And the result field "instructions" does not contain "feedback"
