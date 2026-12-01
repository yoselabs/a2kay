@owner @scheduler @spec:call-import @spec:asks @spec:entity-attachments @bundled_jobs
Feature: Split a recording that holds several calls into one conversation per call
  The owner forgot to pause the recorder, so a second call landed in the same recording. After the owner answers the
  split question, the owner cuts the conversation at the second call's start: the original stays the first part, each
  later part is a conversation of its own with its own links, and no full text remains anywhere. The audio stays whole
  on the first part, each part naming its range. Minutes are written per part by the normal job.

  Background:
    Given a fresh vault served over MCP
    And a calls folder is set
    And the owner puts the file "call.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      recorded_at: '2026-10-06T10:00:00Z'
      status: ok
      audio: {duration_sec: 4000, mic: mic.wav, system: system.wav}
      speakers: {me: mic, others: system, S1: diarized}
      ---
      [00:04] me: I will send the tide report.
      [58:32] S1: The crane review starts now.
      [1:02:10] me: Thanks for the fresh start.
      """
    And the job "import-calls" runs with:
      """
      {}
      """
    And a project "Crane rebuild" with:
      """
      {"id": "8", "body": "The crane."}
      """

  Scenario: A recording is cut into two calls, the second with its own title and links
    When the owner splits "conversation/2026-10-06_10-00-00Z" into parts:
      """
      [{"title": "Harbor weekly"}, {"at": "00:58:32", "title": "Crane review", "projects": ["project/8"]}]
      """
    Then the exit code is "0"
    And the output field "changed" is "true"
    And the output field "parts" is "conversation/2026-10-06_10-00-00Z, conversation/2026-10-06_10-58-32Z"
    And the entity "conversation/2026-10-06_10-00-00Z" matches:
      """
      {"title": "Harbor weekly", "fields": {"started_at": "2026-10-06T10:00:00Z", "duration_sec": 3512, "minutes": "pending", "split_decision": "split", "speakers": [{"label": "me"}], "records": [{"file": "mic.wav", "from_sec": 0, "to_sec": 3512}, {"file": "system.wav", "from_sec": 0, "to_sec": 3512}, {"file": "call.md", "kind": "transcript"}]}}
      """
    And the entity "conversation/2026-10-06_10-58-32Z" matches:
      """
      {"title": "Crane review", "fields": {"started_at": "2026-10-06T10:58:32Z", "duration_sec": 488, "trust": "low", "minutes": "pending", "split_decision": "split", "projects": [{"ref": "project/8"}], "speakers": [{"label": "S1"}, {"label": "me"}], "records": [{"file": "mic.wav", "stored": false, "from_sec": 3512, "to_sec": 4000}, {"file": "system.wav", "stored": false, "from_sec": 3512, "to_sec": 4000}]}}
      """
    And the attachment file "conversation/2026-10-06_10-00-00Z/call.md" contains "tide report"
    And the attachment file "conversation/2026-10-06_10-00-00Z/call.md" does not contain "crane review"
    And the attachment file "conversation/2026-10-06_10-58-32Z/2026-10-06_10-58-32Z.call.md" contains "[00:00] S1: The crane review starts now."
    And the attachment file "conversation/2026-10-06_10-58-32Z/2026-10-06_10-58-32Z.call.md" contains "[03:38] me: Thanks"
    And the attachment file "conversation/2026-10-06_10-58-32Z/2026-10-06_10-58-32Z.call.md" does not contain "tide report"

  Scenario: A recording is cut into three calls
    When the owner splits "conversation/2026-10-06_10-00-00Z" into parts:
      """
      [{"title": "Harbor weekly"}, {"at": "00:58:32", "title": "Crane review"}, {"at": "01:02:10", "title": "Closing"}]
      """
    Then the exit code is "0"
    And the output field "parts" is "conversation/2026-10-06_10-00-00Z, conversation/2026-10-06_10-58-32Z, conversation/2026-10-06_11-02-10Z"
    And the entity "conversation/2026-10-06_10-58-32Z" field "fields.duration_sec" is "218"
    And the entity "conversation/2026-10-06_11-02-10Z" field "fields.duration_sec" is "270"
    And the entity "conversation/2026-10-06_11-02-10Z" field "fields.records.0.to_sec" is "4000"

  Scenario Outline: A cut that is out of range or overlaps another is refused and writes nothing
    When the owner splits "conversation/2026-10-06_10-00-00Z" into parts:
      """
      <parts>
      """
    Then the exit code is "2"
    And the output contains "invalid_argument"
    And "conversation/2026-10-06_10-58-32Z" does not exist
    And the attachment file "conversation/2026-10-06_10-00-00Z/call.md" contains "crane review"
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.split_decision" is not set

    Examples:
      | parts |
      | [{"title": "A"}, {"at": "01:20:00", "title": "Beyond the recording"}] |
      | [{"title": "A"}, {"at": "00:00:00", "title": "At the very start"}] |
      | [{"title": "A"}, {"at": "00:58:32", "title": "B"}, {"at": "00:58:32", "title": "C"}] |
      | [{"title": "A"}, {"at": "01:02:10", "title": "B"}, {"at": "00:58:32", "title": "C"}] |
      | [{"title": "A"}, {"at": "00:58:32"}] |

  Scenario: A cut with a field the tool does not have is refused as an unknown argument and writes nothing
    When the owner splits "conversation/2026-10-06_10-00-00Z" into parts:
      """
      [{"title": "A"}, {"at": "00:58:32", "title": "B", "colour": "red"}]
      """
    Then the exit code is "2"
    And the output contains "unknown_argument"
    And "conversation/2026-10-06_10-58-32Z" does not exist
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.split_decision" is not set

  Scenario: Repeating the same cuts changes nothing
    Given the owner splits "conversation/2026-10-06_10-00-00Z" into parts:
      """
      [{"title": "Harbor weekly"}, {"at": "00:58:32", "title": "Crane review"}]
      """
    When the owner splits "conversation/2026-10-06_10-00-00Z" into parts:
      """
      [{"title": "Harbor weekly"}, {"at": "00:58:32", "title": "Crane review"}]
      """
    Then the exit code is "0"
    And the output field "changed" is "false"
    And the output field "parts" is "conversation/2026-10-06_10-00-00Z, conversation/2026-10-06_10-58-32Z"
    When the agent calls "find" with:
      """
      {"type": "conversation"}
      """
    Then the result field "items" has 2 items

  Scenario: The answered question goes, and each part gets its own minutes
    Given the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          write-call-minutes: 5
      """
    And a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "SEVERAL CALLS\n[{\"at\": \"00:00:04\", \"topic\": \"Harbor weekly\"}, {\"at\": \"00:58:32\", \"topic\": \"Crane review\"}]"}
      """
    And the job "write-call-minutes" runs with:
      """
      {}
      """
    When the owner answers the ask "Is “Call, 2026-10-06 10:00:00Z” one call or 2? Suggested parts: 00:00:04 Harbor weekly; 00:58:32 Crane review" with "split"
    And the owner splits "conversation/2026-10-06_10-00-00Z" into parts:
      """
      [{"title": "Harbor weekly"}, {"at": "00:58:32", "title": "Crane review"}]
      """
    Then the exit code is "0"
    And "ask/1" does not exist
    Given a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nA call.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\nA fact.\n"}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 2, "asked": 0, "failed": 0, "waiting": 0}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.minutes" is not set
    And the entity "conversation/2026-10-06_10-58-32Z" field "fields.minutes" is not set

  Scenario: A re-export of the same recording does not bring the merged conversation back
    Given the owner splits "conversation/2026-10-06_10-00-00Z" into parts:
      """
      [{"title": "Harbor weekly"}, {"at": "00:58:32", "title": "Crane review"}]
      """
    When the job "import-calls" runs with:
      """
      {"retranscribed": "attach"}
      """
    Then the result matches:
      """
      {"imported": 0, "unchanged": 1, "changed": 0, "retranscribed": 0, "failed": 0}
      """
    And the attachment file "conversation/2026-10-06_10-00-00Z/call.md" does not contain "crane review"
    And "conversation/2026-10-06_10-00-00Z" has 1 attachment
    When the agent calls "find" with:
      """
      {"type": "conversation"}
      """
    Then the result field "items" has 2 items

  Scenario: The job cuts the recording on its next pass once the owner answered split
    Given the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          write-call-minutes: 5
      """
    And a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "SEVERAL CALLS\n[{\"at\": \"00:00:04\", \"topic\": \"Harbor weekly\"}, {\"at\": \"00:58:32\", \"topic\": \"Crane review\"}]"}
      """
    And the job "write-call-minutes" runs with:
      """
      {}
      """
    When the owner answers the ask "Is “Call, 2026-10-06 10:00:00Z” one call or 2? Suggested parts: 00:00:04 Harbor weekly; 00:58:32 Crane review" with "split"
    Given a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nA call.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\nA fact.\n"}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"split": 1, "written": 2, "asked": 0, "failed": 0, "waiting": 0}
      """
    And "ask/1" does not exist
    And the entity "conversation/2026-10-06_10-00-00Z" matches:
      """
      {"title": "Harbor weekly, 2026-10-06 10:00:00Z", "fields": {"split_decision": "split", "attribution": "pending"}}
      """
    And the entity "conversation/2026-10-06_10-58-32Z" matches:
      """
      {"title": "Crane review, 2026-10-06 10:58:32Z", "fields": {"split_decision": "split", "attribution": "pending"}}
      """
    And the entity "conversation/2026-10-06_10-58-32Z" field "fields.minutes" is not set

  Scenario: A cut sends every part back to be attributed on its own
    Given the owner puts the file "weekly.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      recorded_at: '2026-10-07T10:00:00Z'
      status: ok
      audio: {duration_sec: 4000, mic: mic.wav, system: system.wav}
      calendar:
        - {title: 'Crane rebuild', scheduled_start_sec: 0, scheduled_end_sec: 4000}
      speakers: {me: mic, others: system, S1: diarized}
      ---
      [00:04] me: I will send the tide report.
      [58:32] S1: The crane review starts now.
      """
    And the job "import-calls" runs with:
      """
      {}
      """
    And the job "attribute-calls" runs with:
      """
      {}
      """
    Then the entity "conversation/2026-10-07_10-00-00Z" field "fields.projects.0.ref" is "project/8"
    When the owner splits "conversation/2026-10-07_10-00-00Z" into parts:
      """
      [{"title": "Harbor weekly"}, {"at": "00:58:32", "title": "Crane review"}]
      """
    Then the exit code is "0"
    And the entity "conversation/2026-10-07_10-00-00Z" field "fields.attribution" is "pending"
    And the entity "conversation/2026-10-07_10-00-00Z" field "fields.attributions" is not set
    And the entity "conversation/2026-10-07_10-00-00Z" field "fields.projects" is not set
    And the entity "conversation/2026-10-07_10-58-32Z" field "fields.attribution" is "pending"
