@agent @spec:entity-crud @spec:entity-attachments @spec:id-links
Feature: File meeting notes under a project
  An agent keeps a meeting's notes and transcript as a call linked to the project it was
  about, so the project shows every conversation that touched it.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a local file "transcript.jsonl" containing:
      """
      {"speaker": "Ana Ortiz", "text": "We ship on Friday."}
      {"speaker": "Ben Ruiz", "text": "Agreed."}
      """

  Scenario: The agent files a call with its transcript and the project shows it
    When the agent calls "create" with:
      """
      {
        "type": "call",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "fields": {
          "recorded_at": "2026-10-06T10:00:00Z",
          "participants": ["Ana Ortiz", "Ben Ruiz"],
          "projects": ["project/7"]
        },
        "body": "## Notes\nWe ship on Friday.\n",
        "attach": {"local_file": "transcript.jsonl"}
      }
      """
    Then the result field "ref" is "call/2026-10-06_10-00-00Z"
    And the entity "call/2026-10-06_10-00-00Z" matches:
      """
      {
        "fields": {
          "participants": ["Ana Ortiz", "Ben Ruiz"],
          "projects": [{"ref": "project/7", "title": "Harbor migration"}]
        }
      }
      """
    And "call/2026-10-06_10-00-00Z" has 1 attachment
    And the entity "project/7" matches:
      """
      {"links": [{"dir": "in", "ref": "call/2026-10-06_10-00-00Z", "edge": "projects"}]}
      """

  Scenario: A project named by its title resolves to its ref
    When the agent calls "create" with:
      """
      {
        "type": "call",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "fields": {"recorded_at": "2026-10-06T10:00:00Z", "projects": ["Harbor migration"]}
      }
      """
    Then the entity "call/2026-10-06_10-00-00Z" matches:
      """
      {"fields": {"projects": [{"ref": "project/7", "title": "Harbor migration"}]}}
      """

  Scenario: A project name nothing answers to is kept as text with a warning
    When the agent calls "create" with:
      """
      {
        "type": "call",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "fields": {"recorded_at": "2026-10-06T10:00:00Z", "projects": ["Harbor rollout"]}
      }
      """
    Then the result field "ref" is "call/2026-10-06_10-00-00Z"
    And the result field "warnings" contains "unbound_link"

  @bug:a2kay-ywik
  Scenario: A JSON-lines transcript is stored as text and reads back as text
    When the agent calls "create" with:
      """
      {
        "type": "call",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "fields": {"recorded_at": "2026-10-06T10:00:00Z"},
        "attach": {"local_file": "transcript.jsonl"}
      }
      """
    Then "call/2026-10-06_10-00-00Z" has attachment "transcript.jsonl" of type "application/x-ndjson"
    When the agent reads attachment "transcript.jsonl" of "call/2026-10-06_10-00-00Z" as text
    Then the text is:
      """
      {"speaker": "Ana Ortiz", "text": "We ship on Friday."}
      {"speaker": "Ben Ruiz", "text": "Agreed."}
      """

  Scenario: A call filed as a child of the project is refused with the kinds a project holds
    When the agent calls "create" with:
      """
      {
        "type": "call",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "parent": "project/7",
        "fields": {"recorded_at": "2026-10-06T10:00:00Z"}
      }
      """
    Then the call is refused with "child_type_not_permitted"
    And the refusal matches:
      """
      {"details": {"parent_type": "project", "child_type": "call"}}
      """
    When the agent calls "find" with:
      """
      {"type": "call"}
      """
    Then nothing is found

  Scenario: A transcript outside the attach folders is refused and no call is written
    Given a local file "secret.txt" outside the attach folders containing:
      """
      Not for the vault.
      """
    When the agent calls "create" with:
      """
      {
        "type": "call",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "fields": {"recorded_at": "2026-10-06T10:00:00Z"},
        "attach": {"local_file": "secret.txt"}
      }
      """
    Then the call is refused with "invalid_argument"
    And the refusal matches:
      """
      {"details": {"argument": "attach.local_file"}}
      """
    When the agent calls "find" with:
      """
      {"type": "call"}
      """
    Then nothing is found
