@agent @spec:attachment-inbox @spec:entity-attachments @spec:mcp-surface
Feature: Hand over a file from a remote session
  An agent on another machine cannot give the server a path to read, so it files what the file said as notes.

  Background:
    Given a fresh vault served over MCP, reachable from other machines

  @known_bug:a2kay-uoud
  Scenario: The agent saves the file's content as a capture, since it cannot attach the file
    Then the tool list field "create.attach" is not set
    And the tool list field "update.attach" is not set
    When the agent calls "create" with:
      """
      {"type": "capture", "title": "Pier survey notes", "id": "pier-survey", "body": "Berth 4 needs new fenders.\n"}
      """
    Then "capture/pier-survey" has 0 attachments
    When the agent reads "capture/pier-survey"
    Then the section text contains "Berth 4 needs new fenders."

  Scenario: An attach the remote server does not offer is refused naming the argument
    Given a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a local file "survey.txt" containing:
      """
      Berth 4 needs new fenders.
      """
    And the agent has read "project/7"
    When the agent attaches "survey.txt" to "project/7" with the version it read
    Then the call is refused with "unknown_argument"
    And the refusal field "details.argument" is "attach"
    And "project/7" has 0 attachments
