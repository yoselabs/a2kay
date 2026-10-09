@agent @spec:feedback-loop @spec:self-correcting-errors
Feature: Report friction mid-task
  An agent that hit something confusing tells the owner about it in one call, then carries
  on with what it was doing.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.

      ## Risks
      Tide tables are wrong.
      """

  Scenario: After a confusing refusal the agent reports it and finishes the read
    When the agent reads section "Risks" of "project/7"
    Then the call is refused with "unknown_section"
    When the agent calls "feedback" with:
      """
      {
        "situation": "reading the risks of the Harbor migration",
        "friction": "section wanted the heading slug, not the heading",
        "suggestion": "accept the heading as written",
        "kind": "confusion"
      }
      """
    Then the result field "id" is set
    And the result field "kind" is "confusion"
    When the agent reads section "risks" of "project/7"
    Then the section text contains "Tide tables are wrong."

  Scenario: A report with only the situation and the friction is filed as ux
    When the agent calls "feedback" with:
      """
      {"situation": "listing decisions", "friction": "the rows had no dates"}
      """
    Then the result field "id" is set
    And the result field "kind" is "ux"

  Scenario: A report without the friction is refused
    When the agent calls "feedback" with:
      """
      {"situation": "listing decisions"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.argument" is "friction"

  Scenario: A report is not knowledge, so find never returns it
    When the agent calls "feedback" with:
      """
      {"situation": "walking links", "friction": "the gangway edge was missing"}
      """
    And the agent finds "gangway"
    Then nothing is found
