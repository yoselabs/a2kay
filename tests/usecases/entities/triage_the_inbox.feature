@agent @spec:inbox-kind @spec:entity-crud @spec:id-links
Feature: Triage the inbox
  An agent works through what arrived unfiled, oldest first, and turns each inbox item into the
  entity it really is, or parks or drops it, so the inbox empties.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And an inbox "Tide gauges could replace the tables" with:
      """
      {"fields": {"subtype": "idea", "arrived_at": "2026-10-02T09:00:00Z"}}
      """
    And an inbox "Call the harbor master" with:
      """
      {"fields": {"subtype": "task", "arrived_at": "2026-10-01T09:00:00Z"}}
      """

  Scenario: The agent turns the oldest-first inbox into an option and marks the inbox item absorbed
    When the agent calls "find" with:
      """
      {"type": "inbox", "where": {"status": "@open"}, "order": "when"}
      """
    Then the results are "inbox/2, inbox/1"
    When the agent calls "create" with:
      """
      {"type": "option", "fields": {"source_lost": "fixture"}, "title": "Use tide gauges", "id": "9", "parent": "project/7", "body": "Notes on Use tide gauges.\n"}
      """
    And the agent calls "update" with:
      """
      {"ref": "inbox/1", "fields": {"status": "absorbed", "absorbed_into": "option/9"}}
      """
    Then the entity "inbox/1" matches:
      """
      {"fields": {"status": "absorbed", "absorbed_into": {"ref": "option/9", "title": "Use tide gauges"}}}
      """
    When the agent calls "find" with:
      """
      {"type": "inbox", "where": {"status": "@open"}, "order": "when"}
      """
    Then the results are "inbox/2"

  Scenario: Absorbed without what it became is refused and the inbox item stays in the inbox
    When the agent calls "update" with:
      """
      {"ref": "inbox/1", "fields": {"status": "absorbed"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "required_field", "field": "absorbed_into"}]}}
      """
    And the refusal field "details.kind" is "inbox"
    When the agent calls "find" with:
      """
      {"type": "inbox", "where": {"status": "@open"}, "order": "when"}
      """
    Then the results are "inbox/2, inbox/1"

  Scenario: A parked inbox item stays in the inbox and a dropped one leaves it
    When the agent calls "update" with:
      """
      {"ref": "inbox/1", "fields": {"status": "parked"}}
      """
    And the agent calls "update" with:
      """
      {"ref": "inbox/2", "fields": {"status": "dropped"}}
      """
    And the agent calls "find" with:
      """
      {"type": "inbox", "where": {"status": "@open"}, "order": "when"}
      """
    Then the results are "inbox/1"

  Scenario: What an inbox item became may be named by its title
    When the agent calls "update" with:
      """
      {"ref": "inbox/2", "fields": {"status": "absorbed", "absorbed_into": "Harbor migration"}}
      """
    Then the entity "inbox/2" matches:
      """
      {"fields": {"absorbed_into": {"ref": "project/7", "title": "Harbor migration"}}}
      """
