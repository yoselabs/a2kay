@agent @spec:inbox-kind @spec:entity-crud
Feature: Drop a thought in the inbox from anywhere
  An agent on any device drops an idea into the inbox in one call, so nothing is lost
  before someone has time to file it.

  Background:
    Given a fresh vault served over MCP

  Scenario: A captured idea lands in the inbox as new
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Ask the ops team about tide gauges", "fields": {"subtype": "idea"}}
      """
    Then the result field "ref" is "inbox/1"
    And the entity "inbox/1" matches:
      """
      {"fields": {"status": "new", "subtype": "idea"}}
      """
    When the agent calls "find" with:
      """
      {"type": "inbox", "where": {"status": "@open"}, "order": "when"}
      """
    Then the results are "inbox/1"

  Scenario: A create retried after a timeout returns the first inbox item, not a twin
    Given an inbox "Ask the ops team about tide gauges" with:
      """
      {"fields": {"subtype": "idea"}}
      """
    When the clock moves on "1m"
    And the agent calls "create" with:
      """
      {"type": "inbox", "title": "Ask the ops team about tide gauges", "fields": {"subtype": "idea"}}
      """
    Then the result field "ref" is "inbox/1"
    And the result field "changed" is "false"
    And the result field "duplicate_of" is "inbox/1"
    And the result field "warnings" contains "deduplicated"
    When the agent calls "find" with:
      """
      {"type": "inbox"}
      """
    Then the results are "inbox/1"

  @spec:no-duplicate-entities
  Scenario: An identical create long afterwards still returns the first inbox item
    Given an inbox "Ask the ops team about tide gauges" with:
      """
      {"fields": {"subtype": "idea"}}
      """
    When the clock moves on "720h"
    And the agent calls "create" with:
      """
      {"type": "inbox", "title": "Ask the ops team about tide gauges", "fields": {"subtype": "idea"}}
      """
    Then the result field "ref" is "inbox/1"
    And the result field "duplicate_of" is "inbox/1"
    And the result field "changed" is "false"
    When the agent calls "find" with:
      """
      {"type": "inbox"}
      """
    Then the results are "inbox/1"

  @bug:a2kay-p0h0.89
  Scenario: A second inbox item with the same title is refused, naming the first
    Given an inbox "Ask the ops team about tide gauges" with:
      """
      {"fields": {"subtype": "idea"}}
      """
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Ask the ops team about tide gauges", "fields": {"subtype": "task"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "duplicate_entity", "existing": ["inbox/1"]}]}}
      """
    And the refusal field "message" contains "update it"
    And "inbox/2" does not exist

  @bug:a2kay-p0h0.91
  Scenario: An inbox item is stamped with when it arrived
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Ask the ops team about tide gauges"}
      """
    Then the entity "inbox/1" field "fields.arrived_at" is set

  @bug:a2kay-p0h0.90
  Scenario: A title with a line break is refused and nothing is captured
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Ask the ops team\nabout tide gauges"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal matches:
      """
      {"details": {"argument": "title"}}
      """
    When the agent calls "find" with:
      """
      {"type": "inbox"}
      """
    Then nothing is found

  Scenario: A title holding link markup is refused with the plain title to write
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Call [[Acme]] about gauges"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "title_markup", "field": "title"}]}}
      """
    And the refusal field "message" contains "'Call Acme about gauges'"

  Scenario: A declared field's value parked in extra is refused with where it belongs
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Ask the ops team about tide gauges", "fields": {"extra": {"subtype": "idea"}}}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "belongs in subtype, not extra"

  @bug:a2kay-aol7
  Scenario: A value parked in extra that its field would not take is refused with the values it takes
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Ask the ops team about tide gauges", "fields": {"extra": {"status": "single-source"}}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "known_key_in_extra", "key": "status", "allowed": ["new", "parked", "triaged", "absorbed", "dropped"]}]}}
      """

  Scenario: An inbox item whose long body another inbox item holds is written, and the result says so
    Given an inbox "Ask the ops team about tide gauges" with:
      """
      {"body": "The ops team keeps a log of every tide reading at each berth, and the harbor master signs it at the end of each shift, so the readings can be checked against the new gauges when the system goes live next spring at the harbor.\n"}
      """
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Ask the harbor master about tide gauges", "body": "The ops team keeps a log of every tide reading at each berth, and the harbor master signs it at the end of each shift, so the readings can be checked against the new gauges when the system goes live next spring at the harbor.\n"}
      """
    Then the result field "ref" is "inbox/2"
    And the result field "warnings" contains "duplicate_body: inbox/1 holds the same body"
