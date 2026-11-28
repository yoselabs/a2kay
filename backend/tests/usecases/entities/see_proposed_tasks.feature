@agent @spec:task-kind @spec:entity-crud @spec:ontology-engine
Feature: See what is pending from the calls
  What a call leaves to do is a proposed task (ADR 0075): one file per commitment, filed by a job from a call, live until
  the owner decides. Each row says what is owed, by whom, how firmly, and the call it came from. A minutes line is no row.

  Background:
    Given a fresh vault served over MCP
    And a conversation "Harbor weekly" with:
      """
      {"id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z"}, "body": "## Summary\nShip on Friday.\n"}
      """
    And a conversation "Tide call" with:
      """
      {"id": "2026-10-09_12-00-00Z", "fields": {"started_at": "2026-10-09T12:00:00Z"}, "body": "## Summary\nTides.\n"}
      """
    And a conversation "Dock review" with:
      """
      {"id": "2026-10-08_10-00-00Z", "fields": {"started_at": "2026-10-08T10:00:00Z"}, "body": "## Summary\nDocks.\n"}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "body": "Owed by me.", "fields": {"status": "proposed", "owed_by": "me", "firmness": "firm", "due": "2026-10-10", "derived_from": ["[[conversation/2026-10-06_10-00-00Z]]"]}}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Book the pilot boat", "body": "Done already.", "fields": {"status": "done", "owed_by": "others", "derived_from": ["[[conversation/2026-10-06_10-00-00Z]]"]}}
      """
    And the agent calls "create" with:
      """
      {"type": "task", "title": "Chase the buoys", "body": "Owed to me.", "fields": {"status": "proposed", "owed_by": "others", "firmness": "hedged", "due": "2026-10-12", "due_approximate": true, "derived_from": ["[[conversation/2026-10-09_12-00-00Z]]"]}}
      """

  Scenario: The proposed tasks of two calls are live, soonest due first, each with its firmness
    When the agent calls "find" with:
      """
      {"type": "task", "where": {"status": "@live"}, "order": "when", "fields": ["owed_by", "firmness", "status"]}
      """
    Then the result matches:
      """
      {"items": [
        {"title": "Send the tide report", "fields": {"owed_by": "me", "firmness": "firm", "status": "proposed"}},
        {"title": "Chase the buoys", "fields": {"owed_by": "others", "firmness": "hedged", "status": "proposed"}}
      ]}
      """

  Scenario: A done task is not live
    When the agent calls "find" with:
      """
      {"type": "task", "where": {"status": "@done"}, "fields": ["owed_by", "status"]}
      """
    Then the result matches:
      """
      {"items": [{"title": "Book the pilot boat", "fields": {"owed_by": "others", "status": "done"}}]}
      """

  Scenario: The tasks owed by me are the ones labelled me, and a task with a day can be asked by it
    When the agent calls "find" with:
      """
      {"type": "task", "where": {"owed_by": "me", "due>=": "2026-10-10"}}
      """
    Then the result matches:
      """
      {"items": [{"title": "Send the tide report"}]}
      """

  Scenario: A call that left nothing lists no task
    When the agent calls "find" with:
      """
      {"type": "task", "where": {"derived_from": "conversation/2026-10-08_10-00-00Z"}}
      """
    Then the result matches:
      """
      {"total": 0}
      """

  Scenario: A minutes line is no row, and editing the minutes changes no task
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-09_12-00-00Z", "body": "## Summary\nTides.\n\n## Action items\n- [ ] (me) Call the pilot\n"}
      """
    And the agent calls "find" with:
      """
      {"type": "task", "where": {"status": "@live"}}
      """
    Then the result field "items" has 2 items
    When the agent calls "find" with:
      """
      {"type": "action_item"}
      """
    Then the call is refused with "unknown_type"
