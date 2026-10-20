@agent @spec:attachment-inbox @spec:entity-attachments @spec:mcp-surface
Feature: Hand over a file from a remote session
  An agent on another machine cannot give the server a path to read, so it files what the file said as notes.

  Background:
    Given a fresh vault served over MCP, reachable from other machines

  @known_bug:a2kay-uoud
  Scenario: The agent saves the file's content as an inbox item, since it cannot attach the file
    Then the tool list field "create.attach" is not set
    And the tool list field "update.attach" is not set
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Pier survey notes", "id": "pier-survey", "body": "Berth 4 needs new fenders.\n"}
      """
    Then "inbox/pier-survey" has 0 attachments
    When the agent reads "inbox/pier-survey"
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

  Scenario: A body file the remote server does not offer is refused naming the argument
    Given a local file "survey.md" containing:
      """
      Berth 4 needs new fenders.
      """
    Then the tool list field "create.body_file" is not set
    And the tool list field "update.body_file" is not set
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Pier survey notes", "id": "pier-survey", "body_file": {"local_file": "survey.md"}}
      """
    Then the call is refused with "unknown_argument"
    And the refusal field "details.argument" is "body_file"
    And "inbox/pier-survey" does not exist

  Scenario Outline: A batch item or default naming a file to attach is refused naming the argument
    Given a local file "survey.txt" containing:
      """
      Berth 4 needs new fenders.
      """
    When the agent calls "create" with:
      """
      {<shape>}
      """
    Then the call is refused with "unknown_argument"
    And the refusal field "details.argument" is "<argument>"
    And "source/pier-survey" does not exist

    Examples:
      | shape                                                                                           | argument            |
      | "items": [{"title": "Pier survey", "id": "pier-survey", "attach": "survey.txt"}]               | items.0.attach      |
      | "defaults": {"attach": "survey.txt"}, "items": [{"type": "source", "title": "Pier survey"}]     | defaults.attach     |
