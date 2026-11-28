@agent @spec:option-kind @spec:validation-service @spec:discovery-handshake
Feature: Record an option the team weighed
  An agent files a path the team could take, with the assessments behind it, and keeps the paths
  that were refused with why, so a later reader does not walk them again.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """

  Scenario: The agent reads the option's contract, then writes an option with its body
    When the agent calls "intro" with:
      """
      {"kinds": ["option"], "purpose": "write"}
      """
    Then the result matches:
      """
      {"kinds": [{"body": {"policy": "expected", "empty_when": ["status: refused with refused_because and revisit_trigger"]}}]}
      """
    And the result field "kinds.0.guidance" contains "What it is, How it works"
    And the result field "kinds.0.placement" contains "a create names a parent"
    When the agent calls "create" with:
      """
      {"type": "option", "fields": {"source_lost": "fixture"}, "title": "Use tide gauges", "parent": "project/7", "body": "## What it is\nGauges at each berth.\n"}
      """
    Then the result field "ref" is "option/1"

  Scenario: An option with an empty body is refused with what its body is for and when it may stay empty
    When the agent calls "create" with:
      """
      {"type": "option", "fields": {"source_lost": "fixture"}, "title": "Use tide gauges", "parent": "project/7"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "body_policy", "field": "body"}]}}
      """
    And the refusal field "message" contains "What it is, How it works"
    And the refusal field "message" contains "write one"
    And the refusal field "message" contains "status: refused with refused_because and revisit_trigger"

  Scenario: A refused option says why in its fields and needs no body
    When the agent calls "create" with:
      """
      {"type": "option", "title": "Dredge the channel", "parent": "project/7", "fields": {"source_lost": "fixture", "status": "refused", "refused_because": "Only cuts cost per call at full volume.", "revisit_trigger": "Volume passes ten calls a day."}}
      """
    Then the result field "ref" is "option/1"
    And the entity "option/1" field "fields.status" is "refused"

  Scenario: A refused option without its reason is refused, naming the field
    When the agent calls "create" with:
      """
      {"type": "option", "title": "Dredge the channel", "parent": "project/7", "fields": {"source_lost": "fixture", "status": "refused", "revisit_trigger": "Volume passes ten calls a day."}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "required_field", "field": "refused_because", "spec": {"name": "refused_because", "required_when": ["status is refused"]}}]}}
      """
    And the refusal field "details.contract" contains "option"
