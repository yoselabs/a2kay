@agent @spec:task-kind @spec:entity-crud @spec:ontology-engine
Feature: See what is pending from the calls
  The Action items lines of every conversation are rows an agent can ask for (ADR 0075): no file per
  line, each row says what is owed, by whom, and the call and day it came from.

  Background:
    Given a fresh vault served over MCP
    And a conversation "Harbor weekly" with:
      """
      {"id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z"}, "body": "## Summary\nShip on Friday.\n\n## Action items\n- [ ] (me) Send the tide report 📅 2026-10-10\n- [x] (others — Ana Ortiz) Book the pilot boat\n"}
      """
    And a conversation "Dock review" with:
      """
      {"id": "2026-10-08_10-00-00Z", "fields": {"started_at": "2026-10-08T10:00:00Z"}, "body": "## Summary\nDocks.\n\n## Action items\n_(none)_\n"}
      """
    And a conversation "Buoy call" with:
      """
      {"id": "2026-10-09_10-00-00Z", "fields": {"started_at": "2026-10-09T10:00:00Z"}, "body": "## Summary\nBuoys.\n"}
      """
    And a conversation "Tide call" with:
      """
      {"id": "2026-10-09_12-00-00Z", "fields": {"started_at": "2026-10-09T12:00:00Z"}, "body": "## Summary\nTides.\n\n## Action items\n- [ ] (others) Chase the buoys\n"}
      """

  Scenario: The open lines of two calls are listed, newest call first, each with its call and date
    When the agent calls "find" with:
      """
      {"type": "action_item", "where": {"status": "@live"}, "order": "-when", "fields": ["text", "owed_by", "conversation"]}
      """
    Then the result matches:
      """
      {"total": 2, "items": [
        {"title": "Chase the buoys", "when": "2026-10-09T12:00:00Z", "derived_from": "conversation/2026-10-09_12-00-00Z",
         "fields": {"owed_by": "others", "conversation": "conversation/2026-10-09_12-00-00Z"}},
        {"title": "Send the tide report", "when": "2026-10-06T10:00:00Z", "derived_from": "conversation/2026-10-06_10-00-00Z",
         "fields": {"owed_by": "me"}}
      ]}
      """

  Scenario: A done line is marked done and is not live
    When the agent calls "find" with:
      """
      {"type": "action_item", "where": {"status": "done"}, "fields": ["text", "owed_by", "status"]}
      """
    Then the result matches:
      """
      {"total": 1, "items": [{"title": "Book the pilot boat", "fields": {"owed_by": "others — Ana Ortiz", "status": "done"}}]}
      """

  Scenario: The lines owed by me are the ones labelled me, and a line with a date can be asked by its day
    When the agent calls "find" with:
      """
      {"type": "action_item", "where": {"owed_by": "me", "due>=": "2026-10-10"}}
      """
    Then the result matches:
      """
      {"total": 1, "items": [{"title": "Send the tide report"}]}
      """

  Scenario: A section that says none and a call with no section list nothing
    When the agent calls "find" with:
      """
      {"type": "action_item", "where": {"conversation": "conversation/2026-10-08_10-00-00Z"}}
      """
    Then the result matches:
      """
      {"total": 0}
      """

  Scenario: Editing the minutes changes the rows and a row is no file
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-09_12-00-00Z", "body": "## Summary\nTides.\n\n## Action items\n- [x] (others) Chase the buoys\n- [ ] (me) Call the pilot\n"}
      """
    And the agent calls "find" with:
      """
      {"type": "action_item", "where": {"conversation": "conversation/2026-10-09_12-00-00Z", "status": "@live"}}
      """
    Then the result matches:
      """
      {"total": 1, "items": [{"title": "Call the pilot"}]}
      """
