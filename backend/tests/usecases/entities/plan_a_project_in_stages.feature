@agent @spec:entity-crud @spec:ontology-engine @spec:validation-service @spec:id-links
Feature: Plan a project in stages and file work under the stage it belongs to
  A project that runs in phases (a hiring pipeline, a rollout) names them as stages: each is dated, has a goal and an
  exit test, and the pages and conversations of that phase point at it with one stage. The order of the stages is
  their handle, "Stage 1" before "Stage 2"; the current one is the one that is active.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a project "Quay repairs" with id "8" and body:
      """
      ## Plan
      Mend the quay.
      """

  Scenario: Two stages, a page and a conversation in each, found by their stage
    When the agent calls "create" with:
      """
      {"type": "stage", "title": "Survey", "parent": "project/7", "fields": {"status": "done", "starts_on": "2026-09-01", "ends_on": "2026-09-30", "goal": "Know the seabed", "exit_criteria": "Chart signed off"}, "body": "## Outcome\nChart signed off.\n"}
      """
    Then the result field "ref" is "stage/1"
    When the agent calls "create" with:
      """
      {"type": "stage", "title": "Dredging", "parent": "project/7", "fields": {"status": "active", "starts_on": "2026-10-01"}}
      """
    Then the result field "ref" is "stage/2"
    And the entity "stage/1" field "handle" is "Stage 1"
    And the entity "stage/2" field "handle" is "Stage 2"
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Seabed chart", "parent": "project/7", "fields": {"stage": "stage/1"}, "body": "The chart.\n"}
      """
    Then the result field "ref" is "doc/seabed-chart"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Dredging kickoff", "id": "2026-10-02_09-00-00Z", "fields": {"started_at": "2026-10-02T09:00:00Z", "projects": ["project/7"], "stage": "stage/2"}, "body": "## Summary\nStart.\n"}
      """
    Then the result field "ref" is "conversation/2026-10-02_09-00-00Z"
    When the agent calls "find" with:
      """
      {"where": {"stage": "stage/2"}, "rows": "compact"}
      """
    Then the results are "conversation/2026-10-02_09-00-00Z"
    When the agent calls "find" with:
      """
      {"type": "stage", "parent": "project/7", "where": {"status": "active"}, "rows": "compact"}
      """
    Then the results are "stage/2"

  Scenario: Each project numbers its own stages
    When the agent calls "create" with:
      """
      {"type": "stage", "title": "Survey", "parent": "project/7"}
      """
    And the agent calls "create" with:
      """
      {"type": "stage", "title": "Survey", "parent": "project/8"}
      """
    Then the result field "ref" is "stage/2"
    And the entity "stage/2" field "handle" is "Stage 1"

  Scenario: A page cannot name a stage of another project
    When the agent calls "create" with:
      """
      {"type": "stage", "title": "Survey", "parent": "project/8"}
      """
    And the agent calls "create" with:
      """
      {"type": "doc", "title": "Seabed chart", "parent": "project/7", "fields": {"stage": "stage/1"}, "body": "The chart.\n"}
      """
    Then the call is refused with "validation_failed"
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Quay talk", "id": "2026-10-03_09-00-00Z", "fields": {"started_at": "2026-10-03T09:00:00Z", "projects": ["project/7"], "stage": "stage/1"}, "body": "## Summary\nTalk.\n"}
      """
    Then the call is refused with "validation_failed"

  Scenario: A stage lives under a project and nowhere else
    When the agent calls "create" with:
      """
      {"type": "stage", "title": "Survey"}
      """
    Then the call is refused with "invalid_argument"
