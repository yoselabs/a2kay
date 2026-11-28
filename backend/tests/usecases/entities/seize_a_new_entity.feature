@agent @spec:entity-crud @spec:graph-index
Feature: Seize the moment a person, an org or a project is created
  Creating one is the moment to ask the owner about it and to link what already names it. The create result says so,
  and only when there is something to say: a thin entity (a title and at most a line) earns one interview hint, a name that older
  conversations or texts already carry earns a short list of them. A create that earns neither says nothing.
  The server only hints (a2kay-s9ix); the agent decides how to ask and which model links.

  Background:
    Given a fresh vault served over MCP

  Scenario: A person created with a title and at most a line is told to ask the owner, and one with a real body is not
    When the agent calls "create" with:
      """
      {"type": "person", "title": "Dana Reyes"}
      """
    Then the result field "warnings" contains "ask the owner"
    And the result field "warnings" contains "tie to you"
    When the agent calls "create" with:
      """
      {"type": "person", "title": "Ana Ortiz", "body": "Harbor master of the east berth, in charge of the dredging schedule and the pilot rota.\n"}
      """
    Then the result field "warnings" does not contain "ask the owner"

  Scenario: An org and a project get the same hint, and a note does not
    When the agent calls "create" with:
      """
      {"type": "org", "title": "Fabrikam"}
      """
    Then the result field "warnings" contains "ask the owner"
    When the agent calls "create" with:
      """
      {"type": "project", "title": "Harbor migration", "body": "Move the harbor.\n"}
      """
    Then the result field "warnings" contains "ask the owner"
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Call the harbor office"}
      """
    Then the result field "warnings" is not set

  Scenario: A batch of title-only people says it once, at the call
    When the agent calls "create" with:
      """
      {"type": "person", "items": [{"title": "Dana Reyes"}, {"title": "Ana Ortiz"}, {"title": "Sam Okoye"}]}
      """
    Then the result field "warnings" contains "ask the owner"
    And the result field "results.0.warnings" does not contain "ask the owner"
    And the result field "results.2.warnings" does not contain "ask the owner"

  Scenario: A person whose name older conversations already carry is told which, with or without a body
    Given a conversation "Harbor weekly" with:
      """
      {"id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending", "participants": ["Dana Reyes"]}}
      """
    When the agent calls "create" with:
      """
      {"type": "person", "title": "Dana Reyes", "body": "Harbor master of the east berth, in charge of the dredging schedule and the pilot rota.\n"}
      """
    Then the result field "warnings" contains "possibly related"
    And the result field "warnings" contains "conversation/2026-10-06_10-00-00Z"
    And the result field "warnings" does not contain "ask the owner"

  @bug:a2kay-afny
  Scenario: A text that only mentions the name is not listed, a person known by that name is
    Given a doc "Harbor notes" with id "harbor-notes" and body:
      """
      Dana Reyes asked for the dredging plan before the review.
      """
    And the agent calls "create" with:
      """
      {"type": "person", "title": "D. Reyes", "id": "d-reyes", "fields": {"aliases": ["Dana Reyes"]}, "body": "Harbor master of the east berth, in charge of the dredging schedule and the pilot rota.\n"}
      """
    And the agent calls "find" with:
      """
      {"text": "dredging"}
      """
    When the agent calls "create" with:
      """
      {"type": "person", "title": "Dana Reyes", "body": "Harbor master of the east berth, in charge of the dredging schedule and the pilot rota.\n"}
      """
    Then the result field "warnings" contains "same name (person/d-reyes)"
    And the result field "warnings" does not contain "doc/harbor-notes"

  Scenario: A name nothing carries earns no related line
    Given a conversation "Harbor weekly" with:
      """
      {"id": "2026-10-06_10-00-00Z", "fields": {"started_at": "2026-10-06T10:00:00Z", "minutes": "pending", "participants": ["Dana Reyes"]}}
      """
    When the agent calls "create" with:
      """
      {"type": "person", "title": "Sam Okoye", "body": "Harbor master of the east berth, in charge of the dredging schedule and the pilot rota.\n"}
      """
    Then the result field "warnings" does not contain "possibly related"

  Scenario: The related list is capped and says how many more there are
    Given the agent creates 7 conversation entities with:
      """
      {"title": "Harbor weekly {i}", "id": "2026-10-0{i}_10-00-00Z", "fields": {"started_at": "2026-10-0{i}T10:00:00Z", "minutes": "pending", "participants": ["Dana Reyes"]}}
      """
    When the agent calls "create" with:
      """
      {"type": "person", "title": "Dana Reyes", "body": "Harbor master of the east berth, in charge of the dredging schedule and the pilot rota.\n"}
      """
    Then the result field "warnings" contains "+2 more"
