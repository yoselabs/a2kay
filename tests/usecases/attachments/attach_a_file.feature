@agent @spec:entity-attachments @spec:optimistic-concurrency
Feature: Attach a file
  An agent keeps a local file with the entity it belongs to, then reads it back later.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a local file "minutes.txt" containing:
      """
      Decided to ship on Friday.
      Owner: the ops team.
      """

  Scenario: The agent attaches a file and reads it back as text
    When the agent attaches "minutes.txt" to "project/7"
    Then "project/7" has attachment "minutes.txt" of type "text/plain"
    When the agent reads attachment "minutes.txt" of "project/7" as text
    Then the text is:
      """
      Decided to ship on Friday.
      Owner: the ops team.
      """

  Scenario: Attaching the same name twice keeps one attachment with the new content
    When the agent attaches "minutes.txt" to "project/7"
    And the local file "minutes.txt" now contains:
      """
      Moved to Monday.
      """
    And the agent attaches "minutes.txt" to "project/7"
    Then "project/7" has 1 attachment
    When the agent reads attachment "minutes.txt" of "project/7" as text
    Then the text is:
      """
      Moved to Monday.
      """

  Scenario: An attach based on a stale read is refused with the current entity
    Given the agent has read "project/7"
    And someone else retitles "project/7" to "Harbor move"
    When the agent attaches "minutes.txt" to "project/7" with the version it read
    Then the call is refused with "version_conflict"
    And the refusal carries the current title "Harbor move"
    And "project/7" has 0 attachments

  Scenario: A file outside the folders the agent may attach from is refused and nothing is attached
    Given a local file "host-keys.txt" outside the attach folders containing:
      """
      Host *
      """
    And the agent has read "project/7"
    When the agent attaches "host-keys.txt" to "project/7" with the version it read
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "attachment_path_not_allowed"
    And "project/7" has 0 attachments

  Scenario: A .jsonl transcript attaches as newline-delimited JSON and reads back as text
    Given a local file "standup.jsonl" containing:
      """
      {"speaker": "the ops team", "said": "Ship on Friday."}
      {"speaker": "Acme", "said": "Agreed."}
      """
    When the agent attaches "standup.jsonl" to "project/7"
    Then "project/7" has attachment "standup.jsonl" of type "application/x-ndjson"
    When the agent reads attachment "standup.jsonl" of "project/7" as text
    Then the text is:
      """
      {"speaker": "the ops team", "said": "Ship on Friday."}
      {"speaker": "Acme", "said": "Agreed."}
      """

  Scenario: The agent attaches a file in the same call that creates the entity
    When the agent calls "create" with:
      """
      {"type": "project", "title": "Pier extension", "id": "12", "attach": {"local_file": "minutes.txt"}}
      """
    Then "project/12" has attachment "minutes.txt" of type "text/plain"
    And "project/12" has 1 attachment
