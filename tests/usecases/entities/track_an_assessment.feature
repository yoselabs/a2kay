@agent @spec:assessment-kind @spec:entity-crud @spec:id-links
Feature: Track an assessment and its evidence
  An agent states something that could be wrong, then records what backs it and what
  refutes it, so how sure we are is never separated from why.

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
    And an observation "Gauge 3 reads true" with:
      """
      {"id": "gauge-true", "parent": "project/7", "fields": {"date": "2026-09-05", "derived_from": ["source/tide-log"]}}
      """

  Scenario: The agent states an assessment, then marks it supported by an observation
    When the agent calls "create" with:
      """
      {"type": "assessment", "title": "Tide tables are wrong", "id": "31", "parent": "project/7", "fields": {"source_lost": "fixture", "confidence": "medium"}, "body": "Notes on Tide tables are wrong.\n"}
      """
    Then the entity "assessment/31" matches:
      """
      {"fields": {"status": "open", "confidence": "medium"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "assessment/31", "fields": {"status": "supported"}, "add": {"evidence": ["observation/gauge-drift"]}}
      """
    Then the result field "members.evidence" is "observation/gauge-drift"
    And the entity "assessment/31" matches:
      """
      {"fields": {"status": "supported", "evidence": [{"ref": "observation/gauge-drift", "title": "Gauge 3 drifted"}]}}
      """

  Scenario: Evidence is added and removed without a version, however much changed since the agent read
    Given an assessment "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7"}
      """
    And someone else retitles "assessment/31" to "Tide tables are stale"
    When the agent calls "update" with:
      """
      {"ref": "assessment/31", "add": {"evidence": ["observation/gauge-drift"]}}
      """
    And the agent calls "update" with:
      """
      {"ref": "assessment/31", "add": {"evidence": ["observation/gauge-true"]}}
      """
    Then the result field "members.evidence" is "observation/gauge-drift, observation/gauge-true"
    When the agent calls "update" with:
      """
      {"ref": "assessment/31", "remove": {"evidence": ["observation/gauge-drift"]}}
      """
    Then the result field "members.evidence" is "observation/gauge-true"
    And the entity "assessment/31" matches:
      """
      {"title": "Tide tables are stale"}
      """

  Scenario: Anything but members needs the version, and a stale one is still refused
    Given an assessment "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7"}
      """
    When the agent calls "update" with:
      """
      {"ref": "assessment/31", "version": null, "fields": {"confidence": "high"}, "add": {"evidence": ["observation/gauge-drift"]}}
      """
    Then the call is refused with "invalid_argument"
    And the refusal matches:
      """
      {"details": {"argument": "version"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "assessment/31", "version": "stale", "add": {"evidence": ["observation/gauge-drift"]}}
      """
    Then the call is refused with "version_conflict"

  Scenario: Refuted without counter-evidence is refused
    Given an assessment "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7"}
      """
    When the agent calls "update" with:
      """
      {"ref": "assessment/31", "fields": {"status": "refuted"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "required_field", "field": "counter_evidence"}]}}
      """
    And the entity "assessment/31" matches:
      """
      {"fields": {"status": "open"}}
      """

  Scenario: Refuted together with its counter-evidence is accepted
    Given an assessment "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7"}
      """
    When the agent calls "update" with:
      """
      {"ref": "assessment/31", "fields": {"status": "refuted"}, "add": {"counter_evidence": ["observation/gauge-true"]}}
      """
    Then the entity "assessment/31" matches:
      """
      {"fields": {"status": "refuted", "counter_evidence": [{"ref": "observation/gauge-true", "title": "Gauge 3 reads true"}]}}
      """

  Scenario: Evidence of a kind that cannot back an assessment is refused with the kinds that can
    Given an assessment "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7"}
      """
    And an assessment "Gauges are cheap" with:
      """
      {"id": "32", "parent": "project/7"}
      """
    When the agent calls "update" with:
      """
      {"ref": "assessment/31", "add": {"evidence": ["assessment/32"]}}
      """
    Then the call is refused with "link_target_kind"
    And the refusal matches:
      """
      {"details": {"field": "evidence", "actual_kind": "assessment", "accepted_kinds": ["conversation", "doc", "observation", "source"]}}
      """

  Scenario: A confidence outside low, medium and high is refused with the values allowed
    When the agent calls "create" with:
      """
      {"type": "assessment", "title": "Tide tables are wrong", "parent": "project/7", "fields": {"source_lost": "fixture", "confidence": "sure"}, "body": "Notes on Tide tables are wrong.\n"}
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

  @spec:low-trust
  Scenario: An assessment that rests on an observation of a low-trust source reads as low, through the whole chain
    Given a source "Forwarded vendor mail" with:
      """
      {"id": "vendor-mail", "fields": {"trust": "low"}}
      """
    And an observation "Mail: gauge 3 drifted" with:
      """
      {"id": "mail-drift", "parent": "project/7", "fields": {"date": "2026-09-02", "derived_from": ["source/vendor-mail"]}}
      """
    And an assessment "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7"}
      """
    And an assessment "Harbor survey is stale" with:
      """
      {"id": "32", "parent": "project/7"}
      """
    When the agent calls "update" with:
      """
      {"ref": "assessment/31", "add": {"evidence": ["observation/gauge-drift"]}}
      """
    And the agent reads "assessment/31"
    Then the result field "meta.effective_trust" is not set
    When the agent calls "update" with:
      """
      {"ref": "assessment/31", "add": {"evidence": ["observation/mail-drift"]}}
      """
    And the agent reads "assessment/31"
    Then the result field "meta.effective_trust" is "low"
    When the agent calls "update" with:
      """
      {"ref": "assessment/32", "add": {"depends_on": ["assessment/31"]}}
      """
    And the agent reads "assessment/32"
    Then the result field "meta.effective_trust" is "low"
