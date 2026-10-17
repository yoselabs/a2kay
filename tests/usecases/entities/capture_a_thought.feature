@agent @spec:capture-kind @spec:entity-crud
Feature: Capture a thought from anywhere
  An agent on any device drops an idea into the inbox in one call, so nothing is lost
  before someone has time to file it.

  Background:
    Given a fresh vault served over MCP

  Scenario: A captured idea lands in the inbox as new
    When the agent calls "create" with:
      """
      {"type": "capture", "title": "Ask the ops team about tide gauges", "fields": {"subtype": "idea"}}
      """
    Then the result field "ref" is "capture/1"
    And the entity "capture/1" matches:
      """
      {"fields": {"status": "new", "subtype": "idea"}}
      """
    When the agent calls "find" with:
      """
      {"type": "capture", "where": {"status": "@open"}, "order": "when"}
      """
    Then the results are "capture/1"

  Scenario: A create retried after a timeout returns the first capture, not a twin
    Given a capture "Ask the ops team about tide gauges" with:
      """
      {"fields": {"subtype": "idea"}}
      """
    When the clock moves on "1m"
    And the agent calls "create" with:
      """
      {"type": "capture", "title": "Ask the ops team about tide gauges", "fields": {"subtype": "idea"}}
      """
    Then the result field "ref" is "capture/1"
    And the result field "changed" is "false"
    And the result field "warnings" contains "deduplicated"
    When the agent calls "find" with:
      """
      {"type": "capture"}
      """
    Then the results are "capture/1"

  @bug:a2kay-p0h0.89
  Scenario: A second capture with the same title is refused, naming the first
    Given a capture "Ask the ops team about tide gauges" with:
      """
      {"fields": {"subtype": "idea"}}
      """
    When the agent calls "create" with:
      """
      {"type": "capture", "title": "Ask the ops team about tide gauges", "fields": {"subtype": "task"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "duplicate_entity", "existing": ["capture/1"]}]}}
      """
    And the refusal field "message" contains "update it"
    And "capture/2" does not exist

  @bug:a2kay-p0h0.91
  Scenario: A capture is stamped with when it arrived
    When the agent calls "create" with:
      """
      {"type": "capture", "title": "Ask the ops team about tide gauges"}
      """
    Then the entity "capture/1" field "fields.arrived_at" is set

  @bug:a2kay-p0h0.90
  Scenario: A title with a line break is refused and nothing is captured
    When the agent calls "create" with:
      """
      {"type": "capture", "title": "Ask the ops team\nabout tide gauges"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal matches:
      """
      {"details": {"argument": "title"}}
      """
    When the agent calls "find" with:
      """
      {"type": "capture"}
      """
    Then nothing is found

  Scenario: A title holding link markup is refused with the plain title to write
    When the agent calls "create" with:
      """
      {"type": "capture", "title": "Call [[Acme]] about gauges"}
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
      {"type": "capture", "title": "Ask the ops team about tide gauges", "fields": {"extra": {"subtype": "idea"}}}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "belongs in subtype, not extra"

  @bug:a2kay-aol7
  Scenario: A value parked in extra that its field would not take is refused with the values it takes
    When the agent calls "create" with:
      """
      {"type": "capture", "title": "Ask the ops team about tide gauges", "fields": {"extra": {"status": "single-source"}}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "known_key_in_extra", "key": "status", "allowed": ["new", "parked", "triaged", "absorbed", "dropped"]}]}}
      """

  Scenario: A capture whose long body another capture holds is written, and the result says so
    Given a capture "Ask the ops team about tide gauges" with:
      """
      {"body": "The ops team keeps a log of every tide reading at each berth, and the harbor master signs it at the end of each shift, so the readings can be checked against the new gauges when the system goes live next spring at the harbor.\n"}
      """
    When the agent calls "create" with:
      """
      {"type": "capture", "title": "Ask the harbor master about tide gauges", "body": "The ops team keeps a log of every tide reading at each berth, and the harbor master signs it at the end of each shift, so the readings can be checked against the new gauges when the system goes live next spring at the harbor.\n"}
      """
    Then the result field "ref" is "capture/2"
    And the result field "warnings" contains "duplicate_body: capture/1 holds the same body"
