@scheduler @spec:call-import @spec:task-kind @bundled_jobs
Feature: Read a call and file each commitment as a proposed task
  The `read-the-call` job reads one call with what a2kay knows around it (the roster projects, the people, who spoke, the call date)
  and files every commitment it hears as a task: `proposed`, `trust: low`, under a roster project only when the call or its words
  say which, else at the root. The model gives words (a name, a label, "by Friday"); the job decides every field and link from them.
  Its model calls go to the codex lane, never to a Claude model. Fictional calls only.

  Background:
    Given a fresh vault served over MCP
    And a calls folder is set
    And a person "Ada Example" with:
      """
      {"id": "ada-example"}
      """
    And a person "Bo Sample" with:
      """
      {"id": "bo-sample"}
      """
    And a project "Acme Portal" with:
      """
      {"id": "acme-portal", "fields": {"aliases": ["Acme"], "tags": ["roster"]}}
      """
    And a project "Fabrikam Migration" with:
      """
      {"id": "fabrikam-migration", "fields": {"aliases": ["Fabrikam"], "tags": ["roster"]}}
      """
    And the owner puts the file "call.md" in the calls folder containing:
      """
      ---
      transcript_version: 5
      kind: call
      recorded_at: '2026-02-02T10:00:00Z'
      status: ok
      speakers:
        P20: system
        P21: system
        P39: system
      people:
        P20: Ada Example
        P21: Bo Sample
      people_source:
        P20: calendar
        P21: calendar
      ---
      [00:10] P20: I'll send Bo the Acme Portal rollout plan by Friday.

      [00:25] P21: I might get you the Fabrikam Migration inventory in February.

      [00:40] P39: I will review the pricing sheet.
      """
    And the job "import-calls" runs with:
      """
      {}
      """
    And the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          read-the-call: 10
      """
    And a fake "claude" on the path that exits 1
      """
      the filing job must never call a Claude model
      """

  @bug:a2kay-g66z
  Scenario: The scheduled sweep includes old calls and reuses a completed empty reading
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": []}
      """
    When the job "read-the-call" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"read": 1, "failed": 0}
      """
    When the job "read-the-call" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"read": 1, "failed": 0}
      """
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result matches:
      """
      {"stats": {"model_budget": {"jobs": 1, "attempts": 1}}}
      """

  @bug:a2kay-g66z
  Scenario: Daily exhaustion leaves earlier failure asks alone and creates none
    Given the owner puts the file "a2kay/registry.yml" in the config home containing:
      """
      llm:
        daily_attempt_limits:
          read-the-call: 1
      """
    And a fake "codex" on the path that answers in turn:
      """
      not json
      """
    When the job "read-the-call" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"failed": 1}
      """
    When the job "read-the-call" runs with:
      """
      {}
      """
    Then the result matches:
      """
      {"read": 0, "blocked": 0, "failed": 0, "remaining": 1}
      """
    When the agent calls "find" with:
      """
      {"type": "ask", "where": {"asked_by": "job-failure:read-the-call"}}
      """
    Then the result field "items" has 1 items

  @bug:a2kay-qm52
  Scenario: A duplicate title is already filed and later commitments are still processed
    Given a task "Review the pricing sheet" with:
      """
      {"id": "1", "fields": {"status": "done", "urgency": "later"}, "body": "Previously filed.\n"}
      """
    And a fake "codex" on the path that answers in turn:
      """
      {"commitments": [{"title": "Review the pricing sheet", "quote": "I will review the pricing sheet.", "assignee": "P39", "firmness": "firm"}, {"title": "Send the rollout plan", "quote": "I'll send Bo the Acme Portal rollout plan by Friday.", "assignee": "P20", "project": "project/acme-portal", "firmness": "firm"}]}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"read": 1, "failed": 0, "filed": 1}
      """
    And the entity "task/1" field "title" is "Review the pricing sheet"
    And the entity "task/2" field "title" is "Send the rollout plan"

  @bug:a2kay-j7kh.1
  Scenario Outline: Unusable commitment answers are rejected so the next run can ask again
    Given a fake "codex" on the path that answers in turn:
      """
      <answer>
      ---
      {"commitments": []}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"read": 0, "failed": 1}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"read": 1, "failed": 0}
      """
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result matches:
      """
      {"stats": {"model_budget": {"jobs": 1, "attempts": 2}}}
      """

    Examples:
      | answer                        |
      | Not JSON.                     |
      | {"commitments": "not a list"} |

  @bug:a2kay-j7kh.1
  Scenario: An unreadable judge answer is rejected and asked again while the extraction is reused
    Given a task "Review the pricing sheet for Fabrikam" with:
      """
      {"id": "1", "fields": {"status": "proposed", "urgency": "later"}, "body": "Review the sheet.\n"}
      """
    And a fake "codex" on the path that answers in turn:
      """
      {"commitments": [{"title": "Review the pricing sheet", "quote": "I will review the pricing sheet.", "assignee": "P39", "firmness": "firm"}]}
      ---
      Not JSON.
      ---
      {"verdict": "different"}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"read": 0, "failed": 1, "filed": 0}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"read": 1, "failed": 0, "filed": 1}
      """
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result matches:
      """
      {"stats": {"model_budget": {"jobs": 1, "attempts": 3}}}
      """

  Scenario: Every commitment is filed as a proposed low-trust task with each field set or empty by rule, through the codex lane
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Send Bo the Acme Portal rollout plan", "quote": "I'll send Bo the Acme Portal rollout plan by Friday.",
         "assignee": "P20", "owed_to": ["Bo Sample"], "project": "project/acme-portal", "firmness": "firm", "due_words": "by Friday"},
        {"title": "Get Ada the Fabrikam Migration inventory", "quote": "I might get you the Fabrikam Migration inventory in February.",
         "assignee": "Bo Sample", "owed_to": ["P20"], "project": "project/fabrikam-migration", "firmness": "hedged", "due_words": "in February"},
        {"title": "Review the pricing sheet", "quote": "I will review the pricing sheet.",
         "assignee": "P39", "owed_to": [], "project": null, "firmness": "firm", "due_words": null}
      ]}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"read": 1, "filed": 3, "merged": 0, "asked": 0, "failed": 0}
      """
    And the entity "task/1" matches:
      """
      {
        "ancestors": [{"ref": "project/acme-portal"}],
        "fields": {
          "status": "proposed",
          "trust": "low",
          "assignee": {"ref": "person/ada-example"},
          "owed_to": [{"ref": "person/bo-sample"}],
          "firmness": "firm",
          "due": "2026-02-06",
          "derived_from": [{"ref": "conversation/2026-02-02_10-00-00Z"}],
          "excerpts": [{"record": {"ref": "conversation/2026-02-02_10-00-00Z"}, "at": "00:10", "quote": "I'll send Bo the Acme Portal rollout plan by Friday."}]
        }
      }
      """
    And the entity "task/1" field "fields.due_approximate" is not set
    And the entity "task/2" matches:
      """
      {
        "ancestors": [{"ref": "project/fabrikam-migration"}],
        "fields": {
          "status": "proposed",
          "trust": "low",
          "assignee": {"ref": "person/bo-sample"},
          "owed_to": [{"ref": "person/ada-example"}],
          "firmness": "hedged",
          "due": "2026-02-28",
          "due_approximate": true
        }
      }
      """
    And the entity "task/3" matches:
      """
      {"fields": {"status": "proposed", "trust": "low", "firmness": "firm", "urgency": "later", "owed_by": "P39"}}
      """
    And the entity "task/3" field "fields.due" is not set
    And the entity "task/3" field "fields.assignee" is not set
    And the entity "task/3" field "fields.owed_to" is not set
    And the entity "task/3" field "ancestors" has 0 items
    And the fake "codex" log contains "exec"
    And the fake "claude" log is ""

  Scenario: A speaker label nobody matched is never written to a link, whoever the model says it is
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Review the pricing sheet", "quote": "I will review the pricing sheet.",
         "assignee": "P39", "owed_to": ["P39", "Cy Placeholder", "Ada Example"], "project": null, "firmness": "firm", "due_words": null}
      ]}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the entity "task/1" field "fields.assignee" is not set
    And the entity "task/1" field "fields.owed_to" has 1 items
    And the entity "task/1" field "fields.owed_to.0.ref" is "person/ada-example"
    And the entity "task/1" field "fields.owed_by" is "P39"

  Scenario: A relative date resolves against the call date and a period is an approximate day
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Send the rollout plan", "quote": "I'll send Bo the Acme Portal rollout plan by Friday.",
         "assignee": "P20", "owed_to": [], "project": null, "firmness": "firm", "due_words": "by Friday"},
        {"title": "Get the inventory", "quote": "I might get you the Fabrikam Migration inventory in February.",
         "assignee": "P21", "owed_to": [], "project": null, "firmness": "hedged", "due_words": "in February"}
      ]}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the entity "task/1" field "fields.due" is "2026-02-06"
    And the entity "task/1" field "fields.due_approximate" is not set
    And the entity "task/2" field "fields.due" is "2026-02-28"
    And the entity "task/2" field "fields.due_approximate" is "true"

  Scenario: The parent is a roster project only when the call or the item's words say which
    Given the agent calls "update" with:
      """
      {"ref": "conversation/2026-02-02_10-00-00Z", "add": {"projects": ["project/acme-portal", "project/fabrikam-migration"]}}
      """
    And a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Review the pricing sheet", "quote": "I will review the pricing sheet.",
         "assignee": "P39", "owed_to": [], "project": "project/acme-portal", "firmness": "firm", "due_words": null},
        {"title": "Send the rollout plan", "quote": "I'll send Bo the Acme Portal rollout plan by Friday.",
         "assignee": "P20", "owed_to": [], "project": "project/acme-portal", "firmness": "firm", "due_words": null},
        {"title": "Get the inventory", "quote": "I might get you the Fabrikam Migration inventory in February.",
         "assignee": "P21", "owed_to": [], "project": "project/zephyr-billing", "firmness": "hedged", "due_words": null}
      ]}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the entity "task/1" field "ancestors" has 0 items
    And the entity "task/2" field "ancestors.0.ref" is "project/acme-portal"
    And the entity "task/3" field "ancestors" has 0 items

  Scenario: A call with one confirmed project files an unnamed item under it
    Given the agent calls "update" with:
      """
      {"ref": "conversation/2026-02-02_10-00-00Z", "add": {"projects": ["project/acme-portal"]}}
      """
    And a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Review the pricing sheet", "quote": "I will review the pricing sheet.",
         "assignee": "P39", "owed_to": [], "project": "project/acme-portal", "firmness": "firm", "due_words": null}
      ]}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the entity "task/1" field "ancestors.0.ref" is "project/acme-portal"

  Scenario: A call with one confirmed project files an item under it when the model named no project (reverses null means root, a2kay-ptj9.4)
    Given the agent calls "update" with:
      """
      {"ref": "conversation/2026-02-02_10-00-00Z", "add": {"projects": ["project/acme-portal"]}}
      """
    And a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Review the pricing sheet", "quote": "I will review the pricing sheet.",
         "assignee": "P39", "owed_to": [], "project": null, "firmness": "firm", "due_words": null}
      ]}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the entity "task/1" field "ancestors.0.ref" is "project/acme-portal"

  Scenario: A quote the transcript does not hold files nothing and is reported
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Pay the invoice", "quote": "I will pay the invoice tomorrow.",
         "assignee": "P20", "owed_to": [], "project": null, "firmness": "firm", "due_words": "tomorrow"}
      ]}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"filed": 0, "skipped": 1}
      """
    When the agent calls "find" with:
      """
      {"type": "task"}
      """
    Then the result field "items" has 0 items

  Scenario: A second run over the same call files nothing new
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Send the rollout plan", "quote": "I'll send Bo the Acme Portal rollout plan by Friday.",
         "assignee": "P20", "owed_to": [], "project": null, "firmness": "firm", "due_words": "by Friday"}
      ]}
      """
    And the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"read": 1, "filed": 0, "merged": 0, "asked": 0, "unchanged": 1}
      """
    When the agent calls "find" with:
      """
      {"type": "task"}
      """
    Then the result field "items" has 1 items
    And the entity "task/1" field "fields.excerpts" has 1 items
    And the entity "task/1" field "fields.derived_from" has 1 items

  Scenario: The same commitment said in a second call adds that call to the first task
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Send the rollout plan", "quote": "I'll send Bo the Acme Portal rollout plan by Friday.",
         "assignee": "P20", "owed_to": [], "project": null, "firmness": "firm", "due_words": "by Friday"}
      ]}
      """
    And the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    And the owner puts the file "second.md" in the calls folder containing:
      """
      ---
      transcript_version: 5
      kind: call
      recorded_at: '2026-02-04T10:00:00Z'
      status: ok
      speakers:
        P20: system
      people:
        P20: Ada Example
      people_source:
        P20: calendar
      ---
      [00:12] P20: Still on for the Acme Portal rollout plan, I'll send it Friday.
      """
    And the job "import-calls" runs with:
      """
      {}
      """
    And a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Send the Acme Portal rollout plan", "quote": "Still on for the Acme Portal rollout plan, I'll send it Friday.",
         "assignee": "P20", "owed_to": [], "project": null, "firmness": "firm", "due_words": "Friday"}
      ]}
      ---
      {"verdict": "same", "task": "task/1"}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-04_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"filed": 0, "merged": 1, "asked": 0}
      """
    And the entity "task/1" matches:
      """
      {
        "fields": {
          "status": "proposed",
          "derived_from": [{"ref": "conversation/2026-02-02_10-00-00Z"}, {"ref": "conversation/2026-02-04_10-00-00Z"}],
          "excerpts": [
            {"record": {"ref": "conversation/2026-02-02_10-00-00Z"}, "at": "00:10"},
            {"record": {"ref": "conversation/2026-02-04_10-00-00Z"}, "at": "00:12"}
          ]
        }
      }
      """

  Scenario Outline: An ambiguous near-match files a proposed task naming the similar task, once
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Send the rollout plan", "quote": "I'll send Bo the Acme Portal rollout plan by Friday.",
         "assignee": "P20", "owed_to": [], "project": null, "firmness": "firm", "due_words": "by Friday"}
      ]}
      """
    And the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    And the owner puts the file "second.md" in the calls folder containing:
      """
      ---
      transcript_version: 5
      kind: call
      recorded_at: '2026-02-04T10:00:00Z'
      status: ok
      speakers:
        P20: system
      people:
        P20: Ada Example
      people_source:
        P20: calendar
      ---
      [00:12] P20: I will send the rollout plan to the Fabrikam team.
      """
    And the job "import-calls" runs with:
      """
      {}
      """
    And a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "<title>", "quote": "I will send the rollout plan to the Fabrikam team.",
         "assignee": "P20", "owed_to": [], "project": null, "firmness": "firm", "due_words": null}
      ]}
      ---
      <judgment>
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-04_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"filed": 1, "merged": 0, "asked": 0}
      """
    And the entity "task/1" field "fields.derived_from" has 1 items
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-04_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"filed": 0, "merged": 0, "asked": 0}
      """
    And the entity "task/2" matches:
      """
      {"fields": {"status": "proposed", "trust": "low", "derived_from": [{"ref": "conversation/2026-02-04_10-00-00Z"}]}}
      """

    And the entity "task/2" field "body" contains "may be the same commitment as [[task/1]]"
    When the agent calls "find" with:
      """
      {"type": "ask", "where": {"asked_by": "read-the-call:match"}}
      """
    Then nothing is found

    Examples:
      | judgment                                  | title                                   |
      | {"verdict": "unsure", "task": "task/1"}    | Send the rollout plan to the Fabrikam team |
      | {"verdict": "same", "task": "task/missing"} | Send the rollout plan to the Fabrikam team |
      | {"verdict": "different", "task": "task/missing"} | Send the rollout plan to the Fabrikam team |
      | {"verdict": "unsure", "task": "task/1"}    | Send the rollout plan                     |

  Scenario: A re-read after a title edit where the model words the item differently still matches the filed task by its place in the call
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Send the rollout plan", "quote": "I'll send Bo the Acme Portal rollout plan by Friday.",
         "assignee": "P20", "owed_to": [], "project": null, "firmness": "firm", "due_words": "by Friday"}
      ]}
      """
    And the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    And the agent calls "update" with:
      """
      {"ref": "conversation/2026-02-02_10-00-00Z", "title": "Harbor planning reviewed"}
      """
    And a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Send the Acme Portal rollout plan", "quote": "I'll send Bo the Acme Portal rollout plan by Friday.",
         "assignee": "P20", "owed_to": [], "project": null, "firmness": "firm", "due_words": "Friday"}
      ]}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"filed": 0, "unchanged": 1}
      """

  @bug:a2kay-ptj9.23
  Scenario: A created call is read by the creation trigger, with no hand-run
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Send the rollout plan", "quote": "I'll send Bo the Acme Portal rollout plan by Friday.",
         "assignee": "P20", "owed_to": [], "project": null, "firmness": "firm", "due_words": "by Friday"}
      ]}
      """
    When the job "read-the-call" runs with:
      """
      {"node_uris": ["kay://entity/conversation/2026-02-02_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"read": 1, "filed": 1, "failed": 0}
      """

  @bug:a2kay-ptj9.23
  Scenario: A chat is not a call and the trigger reads nothing for it
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": []}
      """
    And a conversation "Side chat" with:
      """
      {"id": "2026-02-03_10-00-00Z", "fields": {"started_at": "2026-02-03T10:00:00Z", "ended_at": "2026-02-03T10:30:00Z", "thread": "unknown", "medium": "chat"}, "body": "## Summary\nA chat.\n"}
      """
    When the job "read-the-call" runs with:
      """
      {"node_uris": ["kay://entity/conversation/2026-02-03_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"read": 0, "filed": 0, "failed": 0}
      """

  @bug:a2kay-ptj9.23
  Scenario: The backstop sweep skips a call that already holds a task
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": [
        {"title": "Send the rollout plan", "quote": "I'll send Bo the Acme Portal rollout plan by Friday.",
         "assignee": "P20", "owed_to": [], "project": null, "firmness": "firm", "due_words": "by Friday"}
      ]}
      """
    And the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"]}
      """
    When the job "read-the-call" runs with:
      """
      {"since": "2026-02-01"}
      """
    Then the result matches:
      """
      {"read": 0, "filed": 0, "unchanged": 0}
      """

  @bug:a2kay-ptj9.23
  Scenario: A call whose transcript is not there yet is skipped, with no failure ask
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": []}
      """
    And a conversation "Late recording" with:
      """
      {"id": "2026-02-04_10-00-00Z", "fields": {"started_at": "2026-02-04T10:00:00Z", "medium": "call"}, "body": "## Summary\nA call.\n"}
      """
    When the job "read-the-call" runs with:
      """
      {"node_uris": ["kay://entity/conversation/2026-02-04_10-00-00Z"]}
      """
    Then the result matches:
      """
      {"read": 0, "skipped": 1, "failed": 0}
      """
    When the agent calls "find" with:
      """
      {"type": "ask", "where": {"asked_by": "job-failure:read-the-call"}}
      """
    Then the result field "items" has 0 items

  @bug:a2kay-ptj9.23
  Scenario: A run out of time starts no new call and reports the rest as remaining
    Given a fake "codex" on the path that answers in turn:
      """
      {"commitments": []}
      """
    When the job "read-the-call" runs with:
      """
      {"conversations": ["conversation/2026-02-02_10-00-00Z"], "stop_after_seconds": 0}
      """
    Then the result matches:
      """
      {"read": 0, "remaining": 1}
      """
