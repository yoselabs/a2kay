@scheduler @spec:llm-adapter @spec:call-import @spec:task-kind @bundled_jobs
Feature: Turn pending call transcripts into reviewable minutes
  Periodic work catches up on pending calls within the owner's explicit model budget.
  Minutes carry no Action items section: commitments live as tasks, filed by the read-the-call job.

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
      ---
      [00:04] me: I will send the tide report.
      """
    And the job "import-calls" runs with:
      """
      {}
      """
    And the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          write-call-minutes: 1
      """

  Scenario: A transcript becomes minutes without an Action items section and no task is filed
    Given a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nHarbor planning.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\nA tide report is needed.\n"}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 1, "failed": 0, "waiting": 0, "coverage": {"eligible": 1, "complete": true, "through": "2026-10-06_10-00-00Z"}}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.minutes" is not set
    And the entity "conversation/2026-10-06_10-00-00Z" field "body" does not contain "Action items"
    When the agent calls "find" with:
      """
      {"type": "task"}
      """
    Then the result field "total" is "0"

  @bug:a2kay-j7kh.1
  Scenario: A paid answer survives an invalid write and is written on the next run
    Given a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nHarbor planning.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\nA tide report is needed.\n"}
      """
    And the next job update fails with "invalid argument"
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 0, "failed": 1, "waiting": 1}
      """
    Given a fake "claude" on the path that exits 1
      """
      No second completion may be bought.
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 1, "failed": 0, "waiting": 0}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "body" contains "A tide report is needed."
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result matches:
      """
      {"stats": {"model_budget": {"jobs": 1, "attempts": 1, "exhausted": 1}}}
      """

  @bug:a2kay-j7kh.2
  Scenario: An edit during the model call is kept with minutes from the one paid answer
    Given a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nHarbor planning.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\nA tide report is needed.\n"}
      """
    And the owner updates a record during the next model call with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "body": "Owner added the harbor context."}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 1, "failed": 0, "waiting": 0}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "body" contains "Owner added the harbor context."
    And the entity "conversation/2026-10-06_10-00-00Z" field "body" contains "A tide report is needed."
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.minutes" is not set
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result matches:
      """
      {"stats": {"model_budget": {"jobs": 1, "attempts": 1, "exhausted": 1}}}
      """

  @bug:a2kay-j7kh.2
  Scenario: Minutes authored during the model call are left for owner review
    Given a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nHarbor planning.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\nA tide report is needed.\n"}
      """
    And the owner updates a record during the next model call with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "body": "## Summary\nOwner's minutes."}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 0, "failed": 1, "waiting": 1}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "body" contains "Owner's minutes."
    And the entity "conversation/2026-10-06_10-00-00Z" field "body" does not contain "A tide report is needed."
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.minutes" is "pending"

  Scenario: Minutes that carry an Action items section are reported and leave the call pending
    Given a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nHarbor planning.\n\n## Decisions & agreements\n_(none)_\n\n## Action items\nSend the tide report without an owner.\n\n## Key facts\n_(none)_\n"}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 0, "failed": 1, "waiting": 1, "coverage": {"complete": false}}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.minutes" is "pending"
    When the agent calls "find" with:
      """
      {"type": "task"}
      """
    Then the result field "total" is "0"

    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "items" has 1 item
    And the result field "notices" has 0 items

  @bug:a2kay-j7kh.1
  Scenario Outline: An unusable answer is asked again rather than replayed forever
    Given the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          write-call-minutes: 2
      """
    And a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "<answer>"}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 0, "failed": 1, "waiting": 1}
      """
    Given a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nHarbor planning.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\nA tide report is needed.\n"}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 1, "failed": 0, "waiting": 0}
      """
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result matches:
      """
      {"stats": {"model_budget": {"jobs": 1, "attempts": 2, "exhausted": 1}}}
      """

    Examples:
      | answer        |
      | Not minutes.  |
      | SEVERAL CALLS |

  Scenario: The budget stops a catch-up and coverage names the remaining gap
    Given the owner puts the file "later.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      recorded_at: '2026-10-07T10:00:00Z'
      status: ok
      ---
      [00:04] me: Check the harbor forecast.
      """
    And the job "import-calls" runs with:
      """
      {}
      """
    And a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nHarbor planning.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\n_(none)_\n"}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 1, "waiting": 1, "blocked": 1, "coverage": {"eligible": 2, "complete": false, "through": "2026-10-06_10-00-00Z"}}
      """
    And the entity "conversation/2026-10-07_10-00-00Z" field "fields.minutes" is "pending"
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "items" has 1 item

  @bug:a2kay-tbu5
  Scenario: A run out of time starts no new completion and leaves the rest to the next run
    Given a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "This must not be requested."}
      """
    When the job "write-call-minutes" runs with:
      """
      {"stop_after_seconds": 0}
      """
    Then the result matches:
      """
      {"written": 0, "out_of_time": 1, "waiting": 1, "coverage": {"eligible": 1, "complete": false}}
      """
    And the fake "claude" log does not contain "Write call minutes"
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.minutes" is "pending"

  Scenario: Authored minutes are preserved even if the pending marker was left on the call
    Given the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-06_10-00-00Z", "body": "## Summary\nThe owner's existing minutes.\n"}
      """
    And a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "This must not replace authored minutes."}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 0, "failed": 1, "waiting": 1}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "body" contains "The owner's existing minutes."
    And the fake "claude" log does not contain "Write call minutes"

  @bug:a2kay-txzo
  Scenario: The model call is a sealed pure completion, not an ordinary Claude session
    Given a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nHarbor planning.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\nA tide report is needed.\n"}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the fake "claude" log contains "--safe-mode --setting-sources  --tools  --strict-mcp-config --disable-slash-commands --no-session-persistence --max-turns 1 --system-prompt"
    And the fake "claude" log does not contain "--bare"
    And the fake "claude" log does not contain "--resume"
    And the fake "claude" log contains "--model claude-sonnet-5-5"

  # Process boundary: real time it cannot fake: each run starts job child interpreters (a fresh python importing a2kay) that talk to the server over its spoke; the process boundary is what the scenario proves (7 s alone)
  @net @subprocess @bug:a2kay-ypd8
  Scenario: A half-hourly backstop catches a missed creation event and does not regenerate completed minutes
    Given a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nHarbor planning.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\n_(none)_\n"}
      """
    When the server stops
    Given only the bundled jobs "write-call-minutes" run
    And the scheduled model providers are ready
    When the owner runs "a2kay admin trust_vault"
    Given the vault is served with its job runtime
    When the scheduler ticks
    Then the last run of "write-call-minutes" field "result" matches:
      """
      {"written": 1, "waiting": 0}
      """
    When the clock moves on "2m"
    And the scheduler ticks
    Then the job "write-call-minutes" run count is "1"
    When the clock moves on "28m"
    And the scheduler ticks
    Then the job "write-call-minutes" run count is "2"
    And the last run of "write-call-minutes" field "result" matches:
      """
      {"written": 0, "waiting": 0}
      """
    And "conversation/2026-10-06_10-00-00Z" has 1 attachment

  Scenario: Missing source integrity is reported before consuming a model attempt
    Given the owner puts the file "Conversations/2026/10/2026-10-06_10-00-00Z.attachments/call.md" in the vault containing:
      """
      Different source bytes, without updating their recorded hash.
      """
    And a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "This must not replace the source."}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 0, "failed": 1, "waiting": 1}
      """
    And the fake "claude" log does not contain "Write call minutes"
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "stats.model_budget" is not set

  # Process boundary: real time it cannot fake: each run starts job child interpreters (a fresh python importing a2kay) that talk to the server over its spoke; the process boundary is what the scenario proves (6 s alone)
  @net @subprocess @bug:a2kay-ww3h.5 @bug:a2kay-ypd8
  Scenario: A repeated failed draft remains visible, unrewritten, after another successful model completion
    Given a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nHarbor planning.\n\n## Decisions & agreements\n_(none)_\n\n## Action items\nA malformed candidate.\n\n## Key facts\n_(none)_\n"}
      """
    When the server stops
    Given only the bundled jobs "write-call-minutes" run
    And the scheduled model providers are ready
    When the owner runs "a2kay admin trust_vault"
    Given the vault is served with its job runtime
    When the scheduler ticks
    Then the last run of "write-call-minutes" field "result.failed" is "1"
    When the agent reads "ask/1"
    Given the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          write-call-minutes: 2
      """
    When the clock moves on "30m"
    And the scheduler ticks
    Then the last run of "write-call-minutes" field "result.failed" is "1"
    And the entity "ask/1" field "meta.version" is "$version_read"
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.minutes" is "pending"

  # --- a recording that holds several calls (a2kay-ba8o.69) -------------------------------------------------------

  Scenario: A recording the model says holds several calls gets a question, not minutes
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
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 0, "asked": 1, "failed": 0, "waiting": 1, "coverage": {"complete": false}}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.minutes" is "pending"
    And the entity "ask/1" matches:
      """
      {"fields": {"asked_by": "write-call-minutes:split", "options": ["one_call", "split"], "on": "2026-10-06T10:00:00Z", "about": [{"ref": "conversation/2026-10-06_10-00-00Z"}], "payload": {"parts": [{"at": "00:00:04", "title": "Harbor weekly", "named_by": "content"}, {"at": "00:58:32", "title": "Crane review", "named_by": "content"}]}}}
      """

  Scenario: A suggested part is named by the calendar event that overlaps it, else by what the model heard
    Given the owner puts the file "second.md" in the calls folder containing:
      """
      ---
      transcript_version: 3
      kind: call
      recorded_at: '2026-10-07T10:00:00Z'
      status: ok
      audio: {duration_sec: 4000, mic: mic.wav, system: system.wav}
      calendar:
        - {title: 'Harbor weekly (moved)', scheduled_start_sec: -60, scheduled_end_sec: 3500}
      ---
      [00:04] me: I will send the tide report.
      [58:32] S1: The crane review starts now.
      """
    And the job "import-calls" runs with:
      """
      {}
      """
    And the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          write-call-minutes: 5
      """
    And a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "SEVERAL CALLS\n[{\"at\": \"00:00:04\", \"topic\": \"Harbor weekly\"}, {\"at\": \"00:58:32\", \"topic\": \"Crane review\"}]"}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the entity "ask/2" matches:
      """
      {"fields": {"about": [{"ref": "conversation/2026-10-07_10-00-00Z"}], "payload": {"parts": [{"at": "00:00:04", "title": "Harbor weekly (moved)", "named_by": "calendar"}, {"at": "00:58:32", "title": "Crane review", "named_by": "content"}]}}}
      """
    And the entity "ask/2" field "body" contains "00:00:04 Harbor weekly (moved) (named by the calendar), speakers: me"
    And the entity "ask/2" field "body" contains "00:58:32 Crane review (named by the content), speakers: S1"

  Scenario: A conversation with an open split question is skipped and not asked twice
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
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 0, "asked": 0, "waiting": 0, "coverage": {"eligible": 0}}
      """
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the result field "items" has 1 item

  Scenario: One call writes the minutes and is never asked again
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
    When the agent reads "ask/1"
    And the agent calls "update" with:
      """
      {"ref": "ask/1", "version": "$version_read", "fields": {"answer": "one_call"}}
      """
    Given a fake "claude" on the path that exits 0
      """
      {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nHarbor planning.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\nA tide report is needed.\n"}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 1, "asked": 0, "waiting": 0}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.minutes" is not set
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.split_decision" is "one_call"
    And "ask/1" does not exist
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 0, "asked": 0, "coverage": {"eligible": 0}}
      """

  Scenario: A cut the split verb refuses leaves the question answered and the call blocked, with a failure ask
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
    When the agent reads "ask/1"
    And the agent calls "update" with:
      """
      {"ref": "ask/1", "version": "$version_read", "fields": {"answer": "split"}}
      """
    When the job "write-call-minutes" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"written": 0, "asked": 0, "failed": 1, "coverage": {"eligible": 0}}
      """
    And the entity "conversation/2026-10-06_10-00-00Z" field "fields.minutes" is "pending"
    And the entity "ask/1" field "fields.answer" is "split"

  # a2kay-cc0s.7: two projects of one client tie on the title, so the minutes call is given them to choose from.
  Rule: A tie between sibling projects is settled by the model, from the shortlist only

    Background:
      Given a project "Acme — Harbor" with id "acme" and body:
        """
        ## Plan
        Berth the cranes.
        """
      And a project "Acme — Berth" with id "berth" and body:
        """
        ## Plan
        Confirm the berth.
        """
      And the owner puts the file "acme.md" in the calls folder containing:
        """
        ---
        transcript_version: 3
        kind: call
        recorded_at: '2026-10-05T10:00:00Z'
        status: ok
        audio:
          duration_sec: 1800
        calendar:
          - title: 'Acme sync'
            scheduled_start_sec: 0
            scheduled_end_sec: 1800
        ---
        [00:04] me: Let us start with the cranes.
        """
      And the job "import-calls" runs with:
        """
        {}
        """

    Scenario: A pick from the shortlist links that project with the model as the evidence
      Given a fake "claude" on the path that exits 0
        """
        {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nCranes.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\n_(none)_\n\nATTRIBUTION {\"pick\": [\"project/acme\"]}"}
        """
      When the job "write-call-minutes" runs with:
        """
        {}
        """
      Then the result matches:
        """
        {"written": 1, "failed": 0}
        """
      And the entity "conversation/2026-10-05_10-00-00Z" matches:
        """
        {"fields": {"projects": [{"ref": "project/acme"}], "attributions": [{"target": "project/acme", "method": "model", "status": "auto"}]}}
        """
      And the entity "conversation/2026-10-05_10-00-00Z" field "fields.projects" has 1 items
      And the entity "conversation/2026-10-05_10-00-00Z" field "fields.minutes" is not set
      And the entity "conversation/2026-10-05_10-00-00Z" field "fields.attribution" is not set

    Scenario: A target the shortlist did not hold is refused and the call stays pending
      Given a fake "claude" on the path that exits 0
        """
        {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nCranes.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\n_(none)_\n\nATTRIBUTION {\"pick\": [\"project/invented\"]}"}
        """
      When the job "write-call-minutes" runs with:
        """
        {}
        """
      Then the result matches:
        """
        {"written": 0, "failed": 1}
        """
      And the entity "conversation/2026-10-05_10-00-00Z" field "fields.minutes" is "pending"
      And the entity "conversation/2026-10-05_10-00-00Z" field "fields.attribution" is "pending"
      And the entity "conversation/2026-10-05_10-00-00Z" field "fields.projects" has 0 items

    Scenario: None is accepted: the minutes are written and no project is linked
      Given a fake "claude" on the path that exits 0
        """
        {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nCranes.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\n_(none)_\n\nATTRIBUTION {\"pick\": \"none\"}"}
        """
      When the job "write-call-minutes" runs with:
        """
        {}
        """
      Then the result matches:
        """
        {"written": 1, "failed": 0}
        """
      And the entity "conversation/2026-10-05_10-00-00Z" field "fields.minutes" is not set
      And the entity "conversation/2026-10-05_10-00-00Z" field "fields.attribution" is not set
      And the entity "conversation/2026-10-05_10-00-00Z" field "fields.projects" has 0 items

    Scenario: An answer that breaks the schema leaves the call pending
      Given a fake "claude" on the path that exits 0
        """
        {"type": "result", "subtype": "success", "is_error": false, "result": "## Summary\nCranes.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\n_(none)_\n\nATTRIBUTION {\"choice\": \"acme\"}"}
        """
      When the job "write-call-minutes" runs with:
        """
        {}
        """
      Then the result matches:
        """
        {"written": 0, "failed": 1}
        """
      And the entity "conversation/2026-10-05_10-00-00Z" field "fields.minutes" is "pending"
      And the entity "conversation/2026-10-05_10-00-00Z" field "fields.projects" has 0 items
