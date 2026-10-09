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

  @known_bug:a2kay-6vgd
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
  Scenario: A second capture with the same title is created with a warning naming the first
    Given a capture "Ask the ops team about tide gauges" with:
      """
      {"fields": {"subtype": "idea"}}
      """
    When the agent calls "create" with:
      """
      {"type": "capture", "title": "Ask the ops team about tide gauges", "fields": {"subtype": "task"}}
      """
    Then the result field "ref" is "capture/2"
    And the result field "warnings" contains "same_title: capture/1"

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
