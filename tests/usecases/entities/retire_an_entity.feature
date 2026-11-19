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
    And a source "Tide log" with:
      """
      {"id": "tide-log"}
      """
    And an observation "Gauge 3 drifted" with:
      """
      {"id": "gauge-drift", "parent": "project/7", "fields": {"date": "2026-09-01", "derived_from": ["source/tide-log"]}}
      """
    And an assessment "Tide tables are wrong" with:
      """
      {
        "id": "31",
        "parent": "project/7",
        "fields": {"evidence": ["observation/gauge-drift"], "source_lost": "fixture"},
        "body": "See [[observation/gauge-drift]] for the drift.\n"
      }
      """

  @bug:a2kay-p0h0.87
  Scenario: A delete refused for its links names each one, and goes through once they are removed
    When the agent calls "delete" with:
      """
      {"ref": "observation/gauge-drift"}
      """
    Then the call is refused with "referenced_required"
    And the refusal matches:
      """
      {"details": {"links": [{"ref": "assessment/31", "via": "field:evidence"}, {"ref": "assessment/31", "via": "body"}]}}
      """
    When the agent calls "update" with:
      """
      {
        "ref": "assessment/31",
        "remove": {"evidence": ["observation/gauge-drift"]},
        "edits": [{"old_string": "[[observation/gauge-drift]]", "new_string": "the gauge log"}]
      }
      """
    And the agent calls "delete" with:
      """
      {"ref": "observation/gauge-drift"}
      """
    Then "observation/gauge-drift" does not exist

  Scenario: A forced delete turns a body link into text, removes a field link, and names who it touched
    When the agent calls "delete" with:
      """
      {"ref": "observation/gauge-drift", "force": true}
      """
    Then the result field "dangling_referrers" is "assessment/31"
    And "observation/gauge-drift" does not exist
    And the entity "assessment/31" field "fields.evidence" is not set
    When the agent reads section "*" of "assessment/31"
    Then the section text contains "See observation/gauge-drift for the drift."
    And the section text does not contain "[["

  @spec:no-duplicate-entities
  Scenario: A delete that names a survivor moves every link to it
    Given an observation "Gauge 3 drifted twin" with:
      """
      {"id": "gauge-twin", "parent": "project/7", "fields": {"date": "2026-09-01", "derived_from": ["source/tide-log"]}}
      """
    And an assessment "Gauge tables agree" with:
      """
      {"id": "32", "parent": "project/7", "fields": {"evidence": ["observation/gauge-drift", "observation/gauge-twin"]}}
      """
    When the agent calls "delete" with:
      """
      {"ref": "observation/gauge-drift", "replace_with": "observation/gauge-twin"}
      """
    Then the result field "dangling_referrers" is "assessment/31, assessment/32"
    And "observation/gauge-drift" does not exist
    And the entity "assessment/31" field "fields.evidence.0.ref" is "observation/gauge-twin"
    And the entity "assessment/32" field "fields.evidence.0.ref" is "observation/gauge-twin"
    And the entity "assessment/32" field "fields.evidence.1" is not set
    When the agent reads section "*" of "assessment/31"
    Then the section text contains "See [[observation/gauge-twin]] for the drift."
    And the section text does not contain "gauge-drift"

  @spec:no-duplicate-entities
  Scenario Outline: A delete names a survivor it cannot use and writes nothing
    When the agent calls "delete" with:
      """
      {"ref": "<target>", "replace_with": "<survivor>"}
      """
    Then the call is refused with "<code>"
    And the entity "<target>" field "title" is set

    Examples:
      | target                  | survivor                | code             |
      | observation/gauge-drift | observation/no-such     | not_found        |
      | observation/gauge-drift | observation/gauge-drift | invalid_argument |
      | observation/gauge-drift | source/tide-log         | invalid_argument |

  @spec:no-duplicate-entities
  Scenario: A survivor does not lift the rule that a parent holding children stays
    Given a project "Other harbor" with:
      """
      {"id": "8"}
      """
    When the agent calls "delete" with:
      """
      {"ref": "project/7", "replace_with": "project/8"}
      """
    Then the call is refused with "referenced_required"
    And the refusal field "details.reason" is "has_children"

  @spec:no-duplicate-entities
  Scenario: Several copies are deleted into one survivor in one call
    Given an observation "Gauge 3 drifted twin" with:
      """
      {"id": "gauge-twin", "parent": "project/7", "fields": {"date": "2026-09-01", "derived_from": ["source/tide-log"]}}
      """
    And an observation "Gauge 3 drifted again" with:
      """
      {"id": "gauge-again", "parent": "project/7", "fields": {"date": "2026-09-01", "derived_from": ["source/tide-log"]}}
      """
    When the agent calls "delete" with:
      """
      {"items": [{"ref": "observation/gauge-drift"}, {"ref": "observation/gauge-again"}], "replace_with": "observation/gauge-twin"}
      """
    Then "observation/gauge-drift" does not exist
    And "observation/gauge-again" does not exist
    And the entity "assessment/31" field "fields.evidence.0.ref" is "observation/gauge-twin"

  @bug:a2kay-wev7
  Scenario: A link in a body alone still holds the delete
    Given an observation "Gauge 4 drifted" with:
      """
      {"id": "gauge-four", "parent": "project/7", "fields": {"date": "2026-09-02", "derived_from": ["source/tide-log"]}}
      """
    And a doc "Gauge log" with:
      """
      {"id": "gauge-log", "parent": "project/7", "body": "Drift seen in [[observation/gauge-four]].\n"}
      """
    When the agent calls "delete" with:
      """
      {"ref": "observation/gauge-four"}
      """
    Then the call is refused with "referenced_required"
    And the refusal matches:
      """
      {"details": {"links": [{"ref": "doc/gauge-log", "via": "body"}]}}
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
      {"details": {"reason": "has_children", "children": ["assessment/31", "observation/gauge-drift"]}}
      """
    And the entity "assessment/31" field "ancestors.-1.ref" is "project/7"

  @bug:a2kay-p0h0.75
  Scenario: A deleted number is never minted again
    Given an inbox "Check gauge 1" with:
      """
      {"fields": {"subtype": "task"}}
      """
    And an inbox "Check gauge 2" with:
      """
      {"fields": {"subtype": "task"}}
      """
    When the agent calls "delete" with:
      """
      {"ref": "inbox/2"}
      """
    And the agent calls "create" with:
      """
      {"type": "inbox", "title": "Check gauge 3"}
      """
    Then the result field "ref" is "inbox/3"

  @bug:a2kay-p0h0.86
  Scenario: A deleted name is never given to a new entity
    Given an observation "Gauge 5 drifted" with:
      """
      {"parent": "project/7", "fields": {"date": "2026-09-03", "derived_from": ["source/tide-log"]}}
      """
    When the agent calls "delete" with:
      """
      {"ref": "observation/gauge-5-drifted"}
      """
    And the agent calls "create" with:
      """
      {"type": "observation", "title": "Gauge 5 drifted", "parent": "project/7", "fields": {"date": "2026-09-04", "derived_from": ["source/tide-log"]}, "body": "Notes on Gauge 5 drifted.\n"}
      """
    Then the result field "ref" is "observation/gauge-5-drifted-2"
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Gauge 5 drifted again", "id": "gauge-5-drifted", "parent": "project/7", "fields": {"date": "2026-09-05", "derived_from": ["source/tide-log"]}, "body": "Notes on Gauge 5 drifted again.\n"}
      """
    Then the call is refused with "id_exists"

  @bug:a2kay-6x01.9.6
  Scenario Outline: A forced delete that would strip a judgement's last basis is refused before anything is written
    Given an assessment "Gauges are cheap" with:
      """
      {"id": "40", "parent": "project/7", "fields": {"evidence": ["observation/gauge-drift"]}}
      """
    And a person "Robin" with:
      """
      {"id": "robin"}
      """
    And a decision "Buy gauges" with:
      """
      {"id": "41", "parent": "project/7", "fields": {"decided_by": "person/robin", "derived_from": ["source/tide-log"]}}
      """
    When the agent calls "delete" with:
      """
      {"ref": "<target>", "force": true}
      """
    Then the call is refused with "referenced_required"
    And the refusal field "details.reason" is "required_link"
    And the refusal field "message" contains "<dependent>"
    And the refusal field "hint" contains "source_lost"
    And the entity "<target>" field "title" is set
    And the entity "<dependent>" field "fields.<field>" is set

    Examples:
      | target                  | dependent       | field        |
      | observation/gauge-drift | assessment/40   | evidence     |
      | source/tide-log         | decision/41     | derived_from |

  @bug:a2kay-6x01.9.6
  Scenario: An update that removes a judgement's last basis is refused and writes nothing
    Given an assessment "Gauges are cheap" with:
      """
      {"id": "40", "parent": "project/7", "fields": {"evidence": ["observation/gauge-drift"]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "assessment/40", "remove": {"evidence": ["observation/gauge-drift"]}}
      """
    Then the call is refused with "validation_failed"
    And the entity "assessment/40" field "fields.evidence" is set
