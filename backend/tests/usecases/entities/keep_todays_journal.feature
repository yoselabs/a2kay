@agent @spec:journal-kind @spec:entity-crud
Feature: Keep today's journal
  An agent writes the day's plan and notes into one entry per date, adding to it through the
  day instead of starting a new one.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """

  Scenario: Today's entry is created once; the same create again returns it
    When the agent calls "create" with:
      """
      {"type": "journal", "title": "2026-10-08", "id": "2026-10-08", "body": "## Plan\nCheck the tide gauges.\n"}
      """
    Then the result field "ref" is "journal/2026-10-08"
    When the agent calls "create" with:
      """
      {"type": "journal", "title": "2026-10-08", "id": "2026-10-08", "body": "## Plan\nCheck the tide gauges.\n"}
      """
    Then the result field "ref" is "journal/2026-10-08"
    And the result field "changed" is "false"
    And the result field "warnings" contains "deduplicated"

  Scenario: Notes are added to the day's entry by an edit
    Given a journal "2026-10-08" with:
      """
      {"id": "2026-10-08", "body": "## Plan\nCheck the tide gauges.\n\n## Notes\nNothing yet.\n"}
      """
    When the agent calls "update" with:
      """
      {"ref": "journal/2026-10-08", "edits": [{"old_string": "Nothing yet.", "new_string": "Gauge 3 was swapped."}]}
      """
    And the agent reads section "*" of "journal/2026-10-08"
    Then the section text contains "Gauge 3 was swapped."
    And the section text contains "Check the tide gauges."

  Scenario: A different entry for a date that has one is refused and the first is kept
    Given a journal "2026-10-08" with:
      """
      {"id": "2026-10-08", "body": "## Plan\nCheck the tide gauges.\n"}
      """
    When the agent calls "create" with:
      """
      {"type": "journal", "title": "2026-10-08", "id": "2026-10-08", "body": "## Plan\nPaint the pier.\n"}
      """
    Then the call is refused with "id_exists"
    When the agent reads section "*" of "journal/2026-10-08"
    Then the section text contains "Check the tide gauges."
    And the section text does not contain "Paint the pier."

  Scenario: A project's day sits under the project
    When the agent calls "create" with:
      """
      {"type": "journal", "title": "2026-10-08", "id": "2026-10-08", "parent": "project/7", "body": "## Notes\nGauge 3 arrived.\n"}
      """
    Then the entity "journal/2026-10-08" field "ancestors.-1.ref" is "project/7"
