@agent @spec:asks @spec:entity-crud
Feature: Answer what the system asked
  An agent notices that the vault has a question for its owner, relays it, and writes the
  answer back so the job that asked can act on it.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a project "Dock rebuild" with id "14" and body:
      """
      ## Plan
      Build the dock.
      """

  Scenario: A new ask is announced on the next call and answered with one of its options
    Given someone else calls "create" with:
      """
      {"type": "ask", "title": "Which project is scan.pdf about?", "fields": {"asked_by": "usecase", "options": ["Harbor migration", "Dock rebuild"]}}
      """
    When the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "notices" contains "1 new ask: Which project is scan.pdf about?"
    And the entity "ask/1" matches:
      """
      {"fields": {"options": ["Harbor migration", "Dock rebuild"]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "ask/1", "fields": {"answer": "Harbor migration"}}
      """
    Then the entity "ask/1" matches:
      """
      {"fields": {"answer": "Harbor migration"}}
      """
    And the result field "notices" has 0 items

  Scenario: An ask is announced once, not on every call
    Given someone else calls "create" with:
      """
      {"type": "ask", "title": "Which project is scan.pdf about?", "fields": {"asked_by": "usecase", "options": ["Harbor migration", "Dock rebuild"]}}
      """
    When the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "notices" contains "1 new ask: Which project is scan.pdf about?"
    When the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "notices" has 0 items

  Scenario: The owner at the command line is told of the open asks on stderr, not in the result
    Given someone else calls "create" with:
      """
      {"type": "ask", "title": "Which project is scan.pdf about?", "fields": {"asked_by": "usecase", "options": ["Harbor migration", "Dock rebuild"]}}
      """
    When the owner runs "a2kay find type=project"
    Then the exit code is "0"
    And the output contains "1 open ask — intro(view='asks') lists them"
    And the output field "items.*.ref" is "project/7, project/14"

  Scenario: An answer that is not one of the options is refused and the ask stays open
    Given someone else calls "create" with:
      """
      {"type": "ask", "title": "Which project is scan.pdf about?", "fields": {"asked_by": "usecase", "options": ["Harbor migration", "Dock rebuild"]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "ask/1", "fields": {"answer": "Both"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "not_an_option", "field": "answer"}]}}
      """
    And the entity "ask/1" field "fields.answer" is not set

  Scenario: A fresh session names a persistent job failure instead of only counting it
    Given someone else calls "create" with:
      """
      {"type": "ask", "title": "Minutes failed: configure the model provider", "fields": {"asked_by": "job-failure:write-call-minutes", "options": ["acknowledged"]}}
      """
    When the server stops
    And the server starts
    And the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "notices" contains "Minutes failed: configure the model provider"
    When the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "notices" has 0 items
