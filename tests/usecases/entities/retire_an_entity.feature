@agent @spec:entity-crud @spec:id-links @spec:store-lifecycle
Feature: Retire an entity cleanly
  An agent deletes something that is no longer true without leaving a link anywhere that
  points at nothing, and without its ref ever coming back as something else.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a signal "Gauge 3 drifted" with:
      """
      {"id": "gauge-drift", "parent": "project/7", "fields": {"date": "2026-09-01"}}
      """
    And a claim "Tide tables are wrong" with:
      """
      {
        "id": "31",
        "parent": "project/7",
        "fields": {"evidence": ["signal/gauge-drift"]},
        "body": "See [[signal/gauge-drift]] for the drift.\n"
      }
      """

  @bug:a2kay-p0h0.87
  Scenario: A delete refused for its links names each one, and goes through once they are removed
    When the agent calls "delete" with:
      """
      {"ref": "signal/gauge-drift"}
      """
    Then the call is refused with "referenced_required"
    And the refusal matches:
      """
      {"details": {"links": [{"ref": "claim/31", "via": "field:evidence"}, {"ref": "claim/31", "via": "body"}]}}
      """
    When the agent calls "update" with:
      """
      {
        "ref": "claim/31",
        "remove": {"evidence": ["signal/gauge-drift"]},
        "edits": [{"old_string": "[[signal/gauge-drift]]", "new_string": "the gauge log"}]
      }
      """
    And the agent calls "delete" with:
      """
      {"ref": "signal/gauge-drift"}
      """
    Then "signal/gauge-drift" does not exist

  Scenario: A forced delete turns a body link into text, removes a field link, and names who it touched
    When the agent calls "delete" with:
      """
      {"ref": "signal/gauge-drift", "force": true}
      """
    Then the result field "dangling_referrers" is "claim/31"
    And "signal/gauge-drift" does not exist
    And the entity "claim/31" field "fields.evidence" is not set
    When the agent reads section "*" of "claim/31"
    Then the section text contains "See signal/gauge-drift for the drift."
    And the section text does not contain "[["

  @bug:a2kay-wev7
  Scenario: A link in a body alone still holds the delete
    Given a signal "Gauge 4 drifted" with:
      """
      {"id": "gauge-four", "parent": "project/7", "fields": {"date": "2026-09-02"}}
      """
    And an artifact "Gauge log" with:
      """
      {"id": "gauge-log", "parent": "project/7", "body": "Drift seen in [[signal/gauge-four]].\n"}
      """
    When the agent calls "delete" with:
      """
      {"ref": "signal/gauge-four"}
      """
    Then the call is refused with "referenced_required"
    And the refusal matches:
      """
      {"details": {"links": [{"ref": "artifact/gauge-log", "via": "body"}]}}
      """

  @bug:a2kay-p0h0.82
  Scenario: A parent is not deleted while it holds children, not even by force
    When the agent calls "delete" with:
      """
      {"ref": "project/7", "force": true}
      """
    Then the call is refused with "referenced_required"
    And the refusal matches:
      """
      {"details": {"reason": "has_children", "children": ["claim/31", "signal/gauge-drift"]}}
      """
    And the entity "claim/31" field "ancestors.-1.ref" is "project/7"

  @bug:a2kay-p0h0.75
  Scenario: A deleted number is never minted again
    Given a capture "Check gauge 1" with:
      """
      {"fields": {"subtype": "task"}}
      """
    And a capture "Check gauge 2" with:
      """
      {"fields": {"subtype": "task"}}
      """
    When the agent calls "delete" with:
      """
      {"ref": "capture/2"}
      """
    And the agent calls "create" with:
      """
      {"type": "capture", "title": "Check gauge 3"}
      """
    Then the result field "ref" is "capture/3"

  @bug:a2kay-p0h0.86
  Scenario: A deleted name is never given to a new entity
    Given a signal "Gauge 5 drifted" with:
      """
      {"parent": "project/7", "fields": {"date": "2026-09-03"}}
      """
    When the agent calls "delete" with:
      """
      {"ref": "signal/gauge-5-drifted"}
      """
    And the agent calls "create" with:
      """
      {"type": "signal", "title": "Gauge 5 drifted", "parent": "project/7", "fields": {"date": "2026-09-04"}, "body": "Notes on Gauge 5 drifted.\n"}
      """
    Then the result field "ref" is "signal/gauge-5-drifted-2"
    When the agent calls "create" with:
      """
      {"type": "signal", "title": "Gauge 5 drifted again", "id": "gauge-5-drifted", "parent": "project/7", "fields": {"date": "2026-09-05"}, "body": "Notes on Gauge 5 drifted again.\n"}
      """
    Then the call is refused with "id_exists"
