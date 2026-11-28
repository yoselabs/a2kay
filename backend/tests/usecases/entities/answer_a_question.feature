@agent @spec:entity-crud @spec:question-kind @spec:ontology-engine
Feature: Answer a question with whatever answered it
  An agent closes a question by naming what answered it: a decision, an experiment, an observation,
  a document, a source, a conversation, or the person who answered.

  Background:
    Given a fresh vault served over MCP
    And a person "Robin Vale" with:
      """
      {"id": "robin"}
      """
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And an assessment "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7"}
      """
    And a decision "Adopt tide gauges" with:
      """
      {"id": "4", "parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    And an experiment "Read gauge 3 for a week" with:
      """
      {"id": "5", "parent": "project/7", "fields": {"tests": ["assessment/31"]}}
      """
    And an observation "Gauge 3 read 40 cm high" with:
      """
      {"id": "gauge-three", "parent": "project/7", "fields": {"date": "2026-09-01", "source_lost": "fixture"}}
      """
    And a doc "Gauge log" with:
      """
      {"id": "gauge-log", "parent": "project/7", "body": "Readings.\n"}
      """
    And a source "Tide report" with:
      """
      {"id": "tide-report"}
      """
    And a conversation "Call with the harbour master" with:
      """
      {"id": "2026-09-30_15-30-00Z", "fields": {"medium": "call"}}
      """

  Scenario Outline: A question is answered by any of the kinds that can answer it
    Given a question "Are the tide tables wrong?" with:
      """
      {"id": "1", "parent": "project/7", "fields": {"kind": "blocking"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "question/1", "fields": {"status": "answered", "answered_by": "<answerer>"}}
      """
    Then the entity "question/1" matches:
      """
      {"fields": {"status": "answered", "answered_by": {"ref": "<answerer>"}}}
      """

    Examples:
      | answerer                       |
      | decision/4                     |
      | experiment/5                   |
      | observation/gauge-three        |
      | doc/gauge-log                  |
      | source/tide-report             |
      | conversation/2026-09-30_15-30-00Z      |
      | person/robin                   |

  Scenario: Something that cannot answer a question is refused
    Given a question "Are the tide tables wrong?" with:
      """
      {"id": "1", "parent": "project/7", "fields": {"kind": "blocking"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "question/1", "fields": {"status": "answered", "answered_by": "assessment/31"}}
      """
    Then the call is refused with "link_target_kind"
