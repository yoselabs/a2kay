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

  # A doc sits under People/robin/docs/rota.md, but its ref is doc/rota: a path spelling of it
  # (the parent's type/id, the folders, the id) is an alias of the ref, and a miss lists the
  # entities whose id ends the way the text does.
  @bug:a2kay-ba8o.5
  Scenario Outline: A placement path to a doc is an alias of its ref
    Given a person "Robin Vale" with:
      """
      {"id": "robin"}
      """
    And a doc "Harbor rota" with:
      """
      {"id": "harbor-rota", "parent": "person/robin"}
      """
    When the agent reads "<path>"
    Then the result field "ref" is "doc/harbor-rota"

    Examples:
      | path                                 |
      | person/robin/docs/harbor-rota        |
      | person/robin/harbor-rota             |

  @bug:a2kay-ba8o.5
  Scenario: A path under another parent does not resolve
    Given a person "Robin Vale" with:
      """
      {"id": "robin"}
      """
    And a doc "Harbor rota" with:
      """
      {"id": "harbor-rota", "parent": "person/robin"}
      """
    When the agent reads "project/7/docs/harbor-rota"
    Then the call is refused with "not_found"

  @bug:a2kay-ba8o.5
  Scenario: The path form addresses the entity in update and delete
    Given a person "Robin Vale" with:
      """
      {"id": "robin"}
      """
    And a doc "Harbor rota" with:
      """
      {"id": "harbor-rota", "parent": "person/robin"}
      """
    When the agent calls "update" with:
      """
      {"ref": "person/robin/docs/harbor-rota", "title": "Dock rota"}
      """
    Then the entity "doc/harbor-rota" field "title" is "Dock rota"
    When the agent calls "delete" with:
      """
      {"ref": "person/robin/docs/harbor-rota"}
      """
    Then "doc/harbor-rota" does not exist

  @bug:a2kay-ba8o.5
  Scenario: A link field holding the path form binds to the entity
    Given a person "Robin Vale" with:
      """
      {"id": "robin"}
      """
    And a project "Dock rebuild" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And an option "Use tide gauges" with:
      """
      {"id": "9", "parent": "project/7"}
      """
    And a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"chooses": ["project/7/options/9"], "decided_by": "person/robin"}}
      """
    Then the entity "decision/1" matches:
      """
      {"fields": {"chooses": [{"ref": "option/9", "title": "Use tide gauges"}]}}
      """

  @bug:a2kay-ba8o.5
  Scenario: A miss lists the entities whose id ends like the text, the closest first
    Given a doc "Harbor rota" with:
      """
      {"id": "harbor-rota"}
      """
    And a doc "Night rota" with:
      """
      {"id": "night-rota"}
      """
    And a doc "Immunizations" with:
      """
      {"id": "immunizations"}
      """
    When the agent reads "person/robin/docs/rota"
    Then the call is refused with "not_found"
    And the refusal suggests "doc/night-rota, doc/harbor-rota"
    And the refusal field "details.candidates.0.ref" is "doc/night-rota"

  @bug:a2kay-ba8o.5
  Scenario: A title spelled like a path is still read as a name first
    Given a person "Robin Vale" with:
      """
      {"id": "robin"}
      """
    And a doc "Harbor rota" with:
      """
      {"id": "harbor-rota", "parent": "person/robin"}
      """
    And a project "person/robin/harbor-rota" with:
      """
      {"id": "60"}
      """
    When the agent reads "person/robin/harbor-rota"
    Then the result field "ref" is "project/60"
