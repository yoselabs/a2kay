@agent @spec:entity-crud @spec:entity-attachments @spec:id-links
Feature: File meeting notes under a project
  An agent keeps a meeting as a call linked to the project it was about: the body is our minutes,
  the transcript a record attachment, so the project shows every conversation that touched it.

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
    And a local file "2026-10-06_10-00-00Z.transcript.md" containing:
      """
      [00:00] S1: We ship on Friday.
      [00:04] S2: Agreed, the cranes are ready.
      """

  Scenario: The agent files a call with its minutes and transcript, and the project shows it
    When the agent calls "create" with:
      """
      {
        "type": "call",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "fields": {
          "recorded_at": "2026-10-06T10:00:00Z",
          "participants": ["Ana Ortiz", "Ben Ruiz"],
          "projects": ["project/7"],
          "records": [
            {"file": "2026-10-06_10-00-00Z_mic.wav", "kind": "audio", "stored": false},
            {"file": "2026-10-06_10-00-00Z.transcript.md", "kind": "transcript", "produced_by": "a speech model"}
          ],
          "speakers": [{"label": "S1", "basis": "named herself at 00:00"}]
        },
        "body": "## Summary\nThe harbor ships on Friday.\n\n## Decisions & agreements\n- Ship on Friday.\n",
        "attach": {"local_file": "2026-10-06_10-00-00Z.transcript.md", "role": "transcript"}
      }
      """
    Then the result field "ref" is "call/2026-10-06_10-00-00Z"
    And the entity "call/2026-10-06_10-00-00Z" matches:
      """
      {
        "fields": {
          "participants": ["Ana Ortiz", "Ben Ruiz"],
          "projects": [{"ref": "project/7", "title": "Harbor migration"}]
        },
        "meta": {"attachments": [{"name": "2026-10-06_10-00-00Z.transcript.md", "role": "transcript"}]}
      }
      """
    And the entity "call/2026-10-06_10-00-00Z" field "fields.records.1.kind" is "transcript"
    And "call/2026-10-06_10-00-00Z" has 1 attachment
    And the entity "project/7" matches:
      """
      {"links": [{"dir": "in", "ref": "call/2026-10-06_10-00-00Z", "edge": "projects"}]}
      """
    When the agent finds "cranes"
    Then the first result is "call/2026-10-06_10-00-00Z"

  Scenario: A call with no minutes is refused, unless its minutes are marked pending
    When the agent calls "create" with:
      """
      {"type": "call", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"recorded_at": "2026-10-06T10:00:00Z"}, "attach": {"local_file": "2026-10-06_10-00-00Z.transcript.md", "role": "transcript"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "minutes: pending"
    When the agent calls "create" with:
      """
      {"type": "call", "title": "Harbor weekly", "id": "2026-10-06_10-00-00Z", "fields": {"recorded_at": "2026-10-06T10:00:00Z", "minutes": "pending"}, "attach": {"local_file": "2026-10-06_10-00-00Z.transcript.md", "role": "transcript"}}
      """
    Then the result field "ref" is "call/2026-10-06_10-00-00Z"

  Scenario: A project named by its title resolves to its ref
    When the agent calls "create" with:
      """
      {
        "type": "call",
        "title": "Harbor weekly",
        "id": "2026-10-06_10-00-00Z",
        "fields": {
          "recorded_at": "2026-10-06T10:00:00Z",
          "projects": [
            "Harbor migration"
          ]
        },
        "body": "Notes on Harbor weekly.\n"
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
        "fields": {
          "recorded_at": "2026-10-06T10:00:00Z",
          "projects": [
            "Harbor rollout"
          ]
        },
        "body": "Notes on Harbor weekly.\n"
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
        "fields": {
          "recorded_at": "2026-10-06T10:00:00Z"
        },
        "attach": {
          "local_file": "transcript.jsonl"
        },
        "body": "Notes on Harbor weekly.\n"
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
        "fields": {
          "recorded_at": "2026-10-06T10:00:00Z"
        },
        "body": "Notes on Harbor weekly.\n"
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
        "fields": {
          "recorded_at": "2026-10-06T10:00:00Z"
        },
        "attach": {
          "local_file": "secret.txt"
        },
        "body": "Notes on Harbor weekly.\n"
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

  @bug:a2kay-6x01.10
  Scenario: A call named by anything but its start instant is refused; without an id it is named by recorded_at
    When the agent calls "create" with:
      """
      {"type": "call", "title": "Harbor weekly", "id": "2026-09-30_15-30-00Z.gmeet", "fields": {"recorded_at": "2026-09-30T15:30:00Z"}, "body": "## Summary\nWe ship on Friday.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "invalid_id", "field": "id"}]}}
      """
    And the refusal field "message" contains "YYYY-MM-DD_HH-MM-SSZ"
    And the refusal field "message" contains "minted from recorded_at"
    When the agent calls "create" with:
      """
      {"type": "call", "title": "Harbor weekly", "fields": {"recorded_at": "2026-09-30T15:30:00Z"}, "body": "## Summary\nWe ship on Friday.\n"}
      """
    Then the result field "ref" is "call/2026-09-30_15-30-00Z"

  Scenario: Notes that link a file path instead of an entity are refused with the link to write
    When the agent calls "create" with:
      """
      {"type": "call", "title": "Harbor weekly", "fields": {"recorded_at": "2026-10-06T10:00:00Z"}, "body": "See [the plan](../Projects/7/README.md).\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "path_link", "field": "body"}]}}
      """
    And the refusal field "message" contains "[[type/id|label]]"
