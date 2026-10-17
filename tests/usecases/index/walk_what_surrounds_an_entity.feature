@agent @spec:graph-index @spec:id-links @spec:read-enrichers
Feature: Walk what surrounds an entity
  An agent reading a decision wants what it rests on, what points at it, and everything
  under the project it sits in.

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
    And the agent creates 22 claim entities with:
      """
      {"id": "{i}", "parent": "project/7", "title": "Claim {i}", "body": "Notes.\n"}
      """
    And a decision "Cache tide tables" with:
      """
      {"id": "42", "parent": "project/7", "fields": {"evidence": ["claim/1", "claim/2", "claim/3", "claim/4", "claim/5", "claim/6", "claim/7", "claim/8", "claim/9", "claim/10", "claim/11", "claim/12", "claim/13", "claim/14", "claim/15", "claim/16", "claim/17", "claim/18", "claim/19", "claim/20", "claim/21", "claim/22"], "decided_by": "person/robin"}}
      """

  Scenario: The agent reads the decision, then lists the evidence the read left out
    When the agent reads "decision/42"
    Then the result field "links" has 20 items
    And the result matches:
      """
      {"links": [{"dir": "out", "ref": "claim/1", "edge": "evidence"}]}
      """
    And the result field "link_counts.out:claim:evidence" is "22"
    When the agent calls "find" with:
      """
      {"outgoing_of": "decision/42", "edge": "evidence", "limit": 50}
      """
    Then the result field "total" is "22"
    When the agent calls "find" with:
      """
      {"backlinks_of": "claim/1", "edge": "evidence"}
      """
    Then the results are "decision/42"

  Scenario: A claim's read shows the decision that rests on it
    When the agent reads "claim/1"
    Then the result matches:
      """
      {"links": [{"dir": "in", "ref": "decision/42", "edge": "evidence"}]}
      """

  Scenario: A parent's read counts its children instead of listing them
    When the agent reads "project/7"
    Then the result field "link_counts.in:claim:contained_in" is "22"
    When the agent calls "find" with:
      """
      {"parent": "project/7", "limit": 0}
      """
    Then the result field "total" is "23"

  Scenario: Everything under a project, or only what sits directly under it
    Given a list "Harbor risks" with:
      """
      {"id": "2", "parent": "project/7"}
      """
    And a list_item "Crane may fail" with:
      """
      {"id": "5", "parent": "list/2"}
      """
    When the agent calls "find" with:
      """
      {"parent": "Harbor migration", "type": ["list", "list_item"]}
      """
    Then the results are "list/2, list_item/5"
    When the agent calls "find" with:
      """
      {"parent": "Harbor migration", "type": ["list", "list_item"], "transitive": false}
      """
    Then the results are "list/2"
    When the agent reads "list_item/5"
    Then the result field "ancestors.*.ref" is "project/7, list/2"

  @bug:a2kay-wj2
  Scenario: A padded id walks the same links as the plain one
    When the agent calls "find" with:
      """
      {"outgoing_of": "decision/0042", "edge": "evidence", "limit": 0}
      """
    Then the result field "total" is "22"
    When the agent reads "decision/0042"
    Then the result field "ref" is "decision/42"

  Scenario: A misspelled edge is refused with the edges that exist
    When the agent calls "find" with:
      """
      {"outgoing_of": "decision/42", "edge": "evidense"}
      """
    Then the call is refused with "invalid_filter"
    And the refusal suggests "evidence"
