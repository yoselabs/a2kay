@agent @spec:vault-search @spec:id-links
Feature: Open an entity by an old code or a name
  An agent holds a code from an old system or a title, not a ref; it finds the entity that
  answers to it and opens it by its ref.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with:
      """
      {"id": "3", "fields": {"aliases": ["H-42"]}}
      """
    And a project "Acme onboarding" with id "42" and body:
      """
      ## Plan
      Welcome Acme.
      """

  Scenario: The agent finds the alias holder and reads it by its ref
    When the agent finds "H-42"
    Then the first result is "project/3"
    And the result field "items.0.alias" is "H-42"
    When the agent reads "project/3"
    Then the result field "ref" is "project/3"

  @bug:a2kay-p0h0.76
  Scenario: A code whose digits are another entity's id does not find that entity
    When the agent finds "H-42"
    Then "project/42" is not among the results
    And the result field "items.0.alias" is "H-42"

  @bug:a2kay-p0h0.94
  Scenario: The exact alias holder ranks first, ahead of the sub-codes under it
    Given an assessment "Crane load is too low" with:
      """
      {"id": "11", "parent": "project/3", "fields": {"aliases": ["H-42#C1"]}}
      """
    And an assessment "Berth is too shallow" with:
      """
      {"id": "12", "parent": "project/3", "fields": {"aliases": ["H-42#C2"]}}
      """
    When the agent finds "H-42"
    Then the first result is "project/3"
    And the result field "items.0.alias" is "H-42"
    And "assessment/11" is among the results
    And "assessment/12" is among the results

  Scenario: The code itself opens the entity that answers to it
    When the agent reads "H-42"
    Then the result field "ref" is "project/3"

  Scenario: A title opens the entity that answers to it
    When the agent reads "Harbor migration"
    Then the result field "ref" is "project/3"

  Scenario: A padded id reads the same entity
    When the agent reads "project/03"
    Then the result field "ref" is "project/3"

  Scenario: A misspelled name is refused with a pointer to find
    When the agent reads "Harbr migration"
    Then the call is refused with "not_found"
    And the refusal field "hint" contains "find(text="

  Scenario: A name two entities answer to is refused with both of them
    Given a person "Acme" with:
      """
      {"id": "51"}
      """
    And a project "Acme" with:
      """
      {"id": "50"}
      """
    When the agent reads "Acme"
    Then the call is refused with "ambiguous_ref"
    And the refusal suggests "person/51, project/50"

  Scenario: At the command line the owner sees both candidates under the refusal
    Given a person "Acme" with:
      """
      {"id": "51"}
      """
    And a project "Acme" with:
      """
      {"id": "50"}
      """
    When the owner runs "a2kay read Acme"
    Then the exit code is "2"
    And the output contains "person/51  Acme"
    And the output contains "project/50  Acme"

  # The owner's person entity and the identity profile carry one name; a link by that name means the person.
  Scenario: The identity profile answers only to its address, so its name opens the person
    Given a person "Ada Quill" with:
      """
      {"id": "7"}
      """
    And a profile "Ada Quill" with id "me" and body:
      """
      Runs the ops team.
      """
    When the agent reads "Ada Quill"
    Then the result field "ref" is "person/7"
    When the agent reads "profile/me"
    Then the result field "ref" is "profile/me"
