@agent @spec:task-kind @spec:entity-crud @spec:ontology-engine @spec:validation-service
Feature: Track a task from open to done
  A task is a commitment someone owes. It is filed by hand here (ADR 0075); what it does
  by default, what it refuses, and the questions an agent asks of the live ones.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """

  Scenario: A task with only a title is open, soon, and sits at the root
    When the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "body": "The report the harbour master asked for.\n"}
      """
    Then the entity "task/1" matches:
      """
      {"fields": {"status": "open", "urgency": "soon"}}
      """

  Scenario: A task sits under a project
    When the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "parent": "project/7", "body": "The report.\n"}
      """
    Then the entity "task/1" matches:
      """
      {"ancestors": [{"ref": "project/7"}]}
      """

  Scenario: A task is not filed under a conversation
    Given a conversation "Call with the harbour master" with:
      """
      {"id": "2026-09-30_15-30-00Z", "fields": {"medium": "call"}}
      """
    When the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "parent": "conversation/2026-09-30_15-30-00Z", "body": "The report.\n"}
      """
    Then the call is refused with "child_type_not_permitted"

  Scenario Outline: A value outside the closed sets is refused with the values that are allowed
    When the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "fields": {<field>}, "body": "The report.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal suggests "<allowed>"

    Examples:
      | field               | allowed                      |
      | "status": "blocked" | proposed, open, doing, done, dropped |
      | "urgency": "asap"   | today, soon, week, later     |
      | "firmness": "candidate" | unaccepted, hedged, firm |

  Scenario: A due date that is not a date is refused
    When the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "fields": {"due": "tomorrow"}, "body": "The report.\n"}
      """
    Then the call is refused with "validation_failed"

  Scenario: A proposed task says who owes it, who waits, how firm it is and that its date is a guess
    Given a person "Ada Example" with:
      """
      {"id": "ada-example"}
      """
    And an org "Acme" with:
      """
      {"id": "acme"}
      """
    When the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "parent": "project/7", "fields": {"assignee": "person/ada-example", "owed_to": ["org/acme"], "firmness": "hedged", "due": "2026-02-06", "due_approximate": true, "status": "proposed", "owed_by": "Ada"}, "body": "The report.\n"}
      """
    Then the entity "task/1" matches:
      """
      {"fields": {"assignee": {"ref": "person/ada-example"}, "owed_to": [{"ref": "org/acme"}], "firmness": "hedged", "due_approximate": true, "status": "proposed", "owed_by": "Ada"}}
      """
    When the agent calls "find" with:
      """
      {"type": "task", "where": {"status": "@live"}, "rows": "compact"}
      """
    Then the results are "task/1"

  Scenario: Firmness is ordered, so a query can ask for at least hedged
    Given a task "Send the tide report" with:
      """
      {"id": "1", "fields": {"firmness": "unaccepted"}, "body": "One.\n"}
      """
    And a task "Book the pilot boat" with:
      """
      {"id": "2", "fields": {"firmness": "hedged"}, "body": "Two.\n"}
      """
    And a task "Order the buoys" with:
      """
      {"id": "3", "fields": {"firmness": "firm"}, "body": "Three.\n"}
      """
    When the agent calls "find" with:
      """
      {"type": "task", "where": {"firmness>=": "hedged"}, "rows": "compact"}
      """
    Then the results are "task/2, task/3"

  Scenario: An approximate due date with no due date is refused
    When the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "fields": {"due_approximate": true}, "body": "The report.\n"}
      """
    Then the call is refused with "validation_failed"

  Scenario: An owner or a party that is not a person or an org is refused
    When the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "fields": {"assignee": "project/7"}, "body": "The report.\n"}
      """
    Then the call is refused with "link_target_kind"
    When the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "fields": {"owed_to": ["project/7"]}, "body": "The report.\n"}
      """
    Then the call is refused with "link_target_kind"

  Scenario: A task under a project that does not exist is refused
    When the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "parent": "project/99", "body": "The report.\n"}
      """
    Then the call is refused with "not_found"

  Scenario: The kind's contract lists the commitment fields
    When the agent calls "intro" with:
      """
      {"kinds": ["task"], "purpose": "write"}
      """
    Then the result field "kinds.0.fields" contains "assignee"
    And the result field "kinds.0.fields" contains "owed_to"
    And the result field "kinds.0.fields" contains "firmness"
    And the result field "kinds.0.fields" contains "due_approximate"

  Scenario: A task names the record it came from in derived_from
    Given a conversation "Call with the harbour master" with:
      """
      {"id": "2026-09-30_15-30-00Z", "fields": {"medium": "call"}}
      """
    When the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "fields": {"derived_from": ["conversation/2026-09-30_15-30-00Z"]}, "body": "The report.\n"}
      """
    Then the entity "task/1" matches:
      """
      {"fields": {"derived_from": [{"ref": "conversation/2026-09-30_15-30-00Z"}]}}
      """

  Scenario: Writing sources on a task is refused and the refusal names derived_from
    Given a conversation "Call with the harbour master" with:
      """
      {"id": "2026-09-30_15-30-00Z", "fields": {"medium": "call"}}
      """
    And a task "Chase the tide report" with:
      """
      {"id": "2", "body": "Chase.\n"}
      """
    When the agent calls "create" with:
      """
      {"type": "task", "title": "Send the tide report", "fields": {"sources": ["conversation/2026-09-30_15-30-00Z"]}, "body": "The report.\n"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "derived_from"
    When the agent calls "update" with:
      """
      {"ref": "task/2", "fields": {"sources": ["conversation/2026-09-30_15-30-00Z"]}}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "derived_from"

  Scenario: The live tasks leave the live set when they are done or dropped
    Given a task "Send the tide report" with:
      """
      {"id": "1", "body": "One.\n"}
      """
    And a task "Book the pilot boat" with:
      """
      {"id": "2", "body": "Two.\n"}
      """
    And a task "Order the buoys" with:
      """
      {"id": "3", "body": "Three.\n"}
      """
    When the agent calls "update" with:
      """
      {"ref": "task/1", "fields": {"status": "doing"}}
      """
    And the agent calls "update" with:
      """
      {"ref": "task/2", "fields": {"status": "done"}}
      """
    And the agent calls "update" with:
      """
      {"ref": "task/3", "fields": {"status": "dropped"}}
      """
    And the agent calls "find" with:
      """
      {"type": "task", "where": {"status": "@live"}, "rows": "compact"}
      """
    Then the results are "task/1"

  Scenario: Tasks waiting on someone else are the live ones that name who
    Given a task "Send the tide report" with:
      """
      {"id": "1", "body": "One.\n"}
      """
    And a task "Book the pilot boat" with:
      """
      {"id": "2", "fields": {"waiting_on": "the harbour master"}, "body": "Two.\n"}
      """
    And a task "Order the buoys" with:
      """
      {"id": "3", "fields": {"waiting_on": "the supplier", "status": "done"}, "body": "Three.\n"}
      """
    When the agent calls "find" with:
      """
      {"type": "task", "where": {"status": "@live", "waiting_on!=": null}, "rows": "compact"}
      """
    Then the results are "task/2"

  Scenario: What is urgent today is the live tasks marked today or soon
    Given a task "Send the tide report" with:
      """
      {"id": "1", "fields": {"urgency": "today"}, "body": "One.\n"}
      """
    And a task "Book the pilot boat" with:
      """
      {"id": "2", "body": "Two.\n"}
      """
    And a task "Order the buoys" with:
      """
      {"id": "3", "fields": {"urgency": "later"}, "body": "Three.\n"}
      """
    When the agent calls "find" with:
      """
      {"type": "task", "where": {"status": "@live", "urgency": "@now"}, "rows": "compact"}
      """
    Then "task/3" is not among the results
    And "task/1" is among the results
    And "task/2" is among the results

  Scenario: The tasks of one project are the ones filed under it
    Given a task "Send the tide report" with:
      """
      {"id": "1", "parent": "project/7", "body": "One.\n"}
      """
    And a task "Order the buoys" with:
      """
      {"id": "2", "body": "Two.\n"}
      """
    When the agent calls "find" with:
      """
      {"type": "task", "parent": "project/7", "rows": "compact"}
      """
    Then the results are "task/1"

  Scenario: The kind's contract tells an agent what to ask
    When the agent calls "intro" with:
      """
      {"kinds": ["task"], "purpose": "write"}
      """
    Then the result field "kinds.0.when_to_use" contains "commitment"
