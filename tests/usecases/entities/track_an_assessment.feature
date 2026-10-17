@agent @spec:claim-kind @spec:entity-crud @spec:id-links
Feature: Track a claim and its evidence
  An agent states something that could be wrong, then records what backs it and what
  refutes it, so how sure we are is never separated from why.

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
    And a signal "Gauge 3 reads true" with:
      """
      {"id": "gauge-true", "parent": "project/7", "fields": {"date": "2026-09-05"}}
      """

  Scenario: The agent states a claim, then marks it supported by a signal
    When the agent calls "create" with:
      """
      {"type": "claim", "title": "Tide tables are wrong", "id": "31", "parent": "project/7", "fields": {"confidence": "medium"}, "body": "Notes on Tide tables are wrong.\n"}
      """
    Then the entity "claim/31" matches:
      """
      {"fields": {"status": "open", "confidence": "medium"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "claim/31", "fields": {"status": "supported"}, "add": {"evidence": ["signal/gauge-drift"]}}
      """
    Then the result field "members.evidence" is "signal/gauge-drift"
    And the entity "claim/31" matches:
      """
      {"fields": {"status": "supported", "evidence": [{"ref": "signal/gauge-drift", "title": "Gauge 3 drifted"}]}}
      """

  Scenario: Refuted without counter-evidence is refused
    Given a claim "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7"}
      """
    When the agent calls "update" with:
      """
      {"ref": "claim/31", "fields": {"status": "refuted"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "required_field", "field": "counter_evidence"}]}}
      """
    And the entity "claim/31" matches:
      """
      {"fields": {"status": "open"}}
      """

  Scenario: Refuted together with its counter-evidence is accepted
    Given a claim "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7"}
      """
    When the agent calls "update" with:
      """
      {"ref": "claim/31", "fields": {"status": "refuted"}, "add": {"counter_evidence": ["signal/gauge-true"]}}
      """
    Then the entity "claim/31" matches:
      """
      {"fields": {"status": "refuted", "counter_evidence": [{"ref": "signal/gauge-true", "title": "Gauge 3 reads true"}]}}
      """

  Scenario: Evidence of a kind that cannot back a claim is refused with the kinds that can
    Given a claim "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7"}
      """
    And a claim "Gauges are cheap" with:
      """
      {"id": "32", "parent": "project/7"}
      """
    When the agent calls "update" with:
      """
      {"ref": "claim/31", "add": {"evidence": ["claim/32"]}}
      """
    Then the call is refused with "link_target_kind"
    And the refusal matches:
      """
      {"details": {"field": "evidence", "actual_kind": "claim", "accepted_kinds": ["artifact", "call", "signal", "source"]}}
      """

  Scenario: A confidence outside low, medium and high is refused with the values allowed
    When the agent calls "create" with:
      """
      {"type": "claim", "title": "Tide tables are wrong", "parent": "project/7", "fields": {"confidence": "sure"}, "body": "Notes on Tide tables are wrong.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "invalid_value", "field": "confidence"}]}}
      """
    And the refusal matches:
      """
      {"details": {"findings": [{"field": "confidence", "allowed": ["low", "medium", "high"]}]}}
      """
