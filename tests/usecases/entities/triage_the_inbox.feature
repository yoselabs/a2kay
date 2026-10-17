@agent @spec:capture-kind @spec:entity-crud @spec:id-links
Feature: Triage the inbox
  An agent works through what arrived unfiled, oldest first, and turns each capture into the
  entity it really is, or parks or drops it, so the inbox empties.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a capture "Tide gauges could replace the tables" with:
      """
      {"fields": {"subtype": "idea", "arrived_at": "2026-10-02T09:00:00Z"}}
      """
    And a capture "Call the harbor master" with:
      """
      {"fields": {"subtype": "task", "arrived_at": "2026-10-01T09:00:00Z"}}
      """

  Scenario: The agent turns the oldest-first inbox into an option and marks the capture absorbed
    When the agent calls "find" with:
      """
      {"type": "capture", "where": {"status": "@open"}, "order": "when"}
      """
    Then the results are "capture/2, capture/1"
    When the agent calls "create" with:
      """
      {"type": "option", "title": "Use tide gauges", "id": "9", "parent": "project/7", "body": "Notes on Use tide gauges.\n"}
      """
    And the agent calls "update" with:
      """
      {"ref": "capture/1", "fields": {"status": "absorbed", "absorbed_into": "option/9"}}
      """
    Then the entity "capture/1" matches:
      """
      {"fields": {"status": "absorbed", "absorbed_into": {"ref": "option/9", "title": "Use tide gauges"}}}
      """
    When the agent calls "find" with:
      """
      {"type": "capture", "where": {"status": "@open"}, "order": "when"}
      """
    Then the results are "capture/2"

  Scenario: Absorbed without what it became is refused and the capture stays in the inbox
    When the agent calls "update" with:
      """
      {"ref": "capture/1", "fields": {"status": "absorbed"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "required_field", "field": "absorbed_into"}]}}
      """
    And the refusal field "details.kind" is "capture"
    When the agent calls "find" with:
      """
      {"type": "capture", "where": {"status": "@open"}, "order": "when"}
      """
    Then the results are "capture/2, capture/1"

  Scenario: A parked capture stays in the inbox and a dropped one leaves it
    When the agent calls "update" with:
      """
      {"ref": "capture/1", "fields": {"status": "parked"}}
      """
    And the agent calls "update" with:
      """
      {"ref": "capture/2", "fields": {"status": "dropped"}}
      """
    And the agent calls "find" with:
      """
      {"type": "capture", "where": {"status": "@open"}, "order": "when"}
      """
    Then the results are "capture/1"

  Scenario: What a capture became may be named by its title
    When the agent calls "update" with:
      """
      {"ref": "capture/2", "fields": {"status": "absorbed", "absorbed_into": "Harbor migration"}}
      """
    Then the entity "capture/2" matches:
      """
      {"fields": {"absorbed_into": {"ref": "project/7", "title": "Harbor migration"}}}
      """
