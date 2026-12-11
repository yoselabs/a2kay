@agent @spec:vault-search @spec:read-only-verbs
Feature: List what is live, new or due
  An agent asked "what is going on" lists entities by status class, date and missing
  fields, counts them, and pages through all of them.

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
    And a decision "Keep the old cranes" with:
      """
      {"id": "1", "parent": "project/7", "fields": {"status": "reversed", "date": "2026-06-02", "decided_by": "person/robin"}}
      """
    And a decision "Cache tide tables" with:
      """
      {"id": "2", "parent": "project/7", "fields": {"status": "accepted", "date": "2026-07-14", "decided_by": "person/robin"}}
      """
    And a decision "Dredge the east berth" with:
      """
      {"id": "3", "parent": "project/7", "fields": {"status": "accepted", "date": "2026-08-03", "decided_by": "person/robin"}}
      """
    And a decision "Hire the ops team" with:
      """
      {"id": "4", "parent": "project/7", "fields": {"status": "accepted", "date": "2026-08-20", "decided_by": "person/robin"}}
      """

  Scenario: The agent lists what is live, then narrows to a month and counts by status
    When the agent calls "find" with:
      """
      {"type": "decision", "where": {"status": "@live"}, "order": "-when"}
      """
    Then the results are "decision/4, decision/3, decision/2"
    When the agent calls "find" with:
      """
      {"type": "decision", "where": {"date>=": "2026-08"}, "counts": ["status"]}
      """
    Then the results are "decision/3, decision/4"
    And the result matches:
      """
      {"counts": [{"field": "status", "values": [{"value": "accepted", "count": 2}]}]}
      """

  Scenario: The agent counts by several fields in one call
    When the agent calls "find" with:
      """
      {"type": "decision", "counts": ["status", "type"]}
      """
    Then the result matches:
      """
      {"counts": [{"field": "status", "values": [{"value": "accepted", "count": 3}, {"value": "reversed", "count": 1}]}, {"field": "type", "values": [{"value": "decision", "count": 4}]}]}
      """
    When the agent calls "find" with:
      """
      {"type": "decision", "counts": ["status", "mood"]}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.argument" is "counts"
    And the refusal suggests "status"

  Scenario: The agent asks for the columns it needs and gets them in the rows, at no cost to a plain find
    When the agent calls "find" with:
      """
      {"type": "decision", "where": {"date>=": "2026-08"}, "fields": ["status", "stage"]}
      """
    Then the results are "decision/3, decision/4"
    And the result matches:
      """
      {"items": [{"ref": "decision/3", "fields": {"status": "accepted"}}, {"ref": "decision/4", "fields": {"status": "accepted"}}]}
      """
    When the agent calls "find" with:
      """
      {"type": "decision", "where": {"date>=": "2026-08"}}
      """
    Then the result field "items.0.fields" is not set

  Scenario: A link column arrives with the title of each entity it names, set or single, in full and compact rows
    Given a task "Send the rota" with:
      """
      {"id": "1", "parent": "project/7", "fields": {"assignee": "person/robin", "owed_to": ["person/robin"]}}
      """
    When the agent calls "find" with:
      """
      {"type": "decision", "where": {"date>=": "2026-08"}, "fields": ["status", "decided_by"]}
      """
    Then the result matches:
      """
      {"items": [{"ref": "decision/3", "fields": {"status": "accepted", "decided_by": "person/robin"}, "titles": {"person/robin": "Robin Vale"}}, {"ref": "decision/4", "titles": {"person/robin": "Robin Vale"}}]}
      """
    When the agent calls "find" with:
      """
      {"type": "decision", "where": {"date>=": "2026-08"}, "fields": ["status"]}
      """
    Then the result field "items.0.titles" is not set
    When the agent calls "find" with:
      """
      {"type": "task", "rows": "compact", "fields": ["owed_to", "assignee"]}
      """
    Then the result field "items.0.titles.person/robin" is "Robin Vale"
    And the result field "items.0.fields.owed_to" is "person/robin"

  @bug:a2kay-6x01.5
  Scenario: The agent lists only refs, titles and statuses when that is all it needs
    When the agent calls "find" with:
      """
      {"type": "decision", "rows": "compact"}
      """
    Then the result matches:
      """
      {"items": [{"ref": "decision/1", "title": "Keep the old cranes", "status": "reversed"}, {"ref": "decision/4", "title": "Hire the ops team", "status": "accepted"}]}
      """
    And the result field "items.0.type" is not set
    And the result field "items.0.when" is not set
    And the result is under 330 bytes
    When the agent calls "find" with:
      """
      {"text": "tide", "rows": "compact"}
      """
    Then the result field "items.0.ref" is "decision/2"
    And the result field "items.0.passages" is not set

  @bug:a2kay-rded
  Scenario: A row leaves out what its ref and its kind already say
    Given an observation "Robin: gauge 3 reads 40 cm high" with:
      """
      {"id": "gauge-3", "parent": "project/7", "fields": {"date": "2026-10-09", "nature": "measured", "source_lost": "fixture", "attributed_to": ["person/robin"]}}
      """
    When the agent calls "find" with:
      """
      {"type": ["observation", "person", "project"]}
      """
    Then the result matches:
      """
      {"items": [{"ref": "observation/gauge-3", "when": "2026-10-09", "summary": "nature=measured"}, {"ref": "person/robin"}, {"ref": "project/7", "children": 5}]}
      """
    And the result field "items.0.type" is not set
    And the result field "items.0.id" is not set
    And the result field "items.0.when_source" is not set
    And the result field "items.1.type" is not set
    And the result field "items.1.id" is not set
    And the result field "items.1.when_source" is not set
    And the result field "items.2.summary" is not set

  Scenario: A column that is no field is refused with the ones that exist, whichever verb form carries it
    When the agent calls "find" with:
      """
      {"type": "decision", "fields": ["mood"]}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.argument" is "fields"
    And the refusal suggests "status"
    When the agent calls "find" with:
      """
      {"text": "cranes", "type": "decision", "fields": ["crm.stge"]}
      """
    Then the call is refused with "invalid_argument"
    And the refusal suggests "status"

  @bug:a2kay-p0h0.95
  Scenario: A date range reads the same with nested operators and with suffixed keys
    When the agent calls "find" with:
      """
      {"type": "decision", "where": {"date": {">=": "2026-07", "<": "2026-08"}}}
      """
    Then the results are "decision/2"
    When the agent calls "find" with:
      """
      {"type": "decision", "where": {"date>=": "2026-07", "date<": "2026-08"}}
      """
    Then the results are "decision/2"

  @bug:a2kay-p0h0.97
  Scenario: Ids are listed in number order
    Given an assessment "Tide tables lag a week" with:
      """
      {"id": "100"}
      """
    And an assessment "Cranes are rated too low" with:
      """
      {"id": "10"}
      """
    And an assessment "The east berth silts up" with:
      """
      {"id": "2"}
      """
    When the agent calls "find" with:
      """
      {"type": "assessment"}
      """
    Then the results are "assessment/2, assessment/10, assessment/100"

  @bug:a2kay-p0h0.97
  Scenario: A field left empty is found with null, a filled one with not null
    Given an assessment "Tide tables lag a week" with:
      """
      {"id": "2"}
      """
    And an assessment "Cranes are rated too low" with:
      """
      {"id": "10", "fields": {"expires": "2027-01-01"}}
      """
    When the agent calls "find" with:
      """
      {"type": "assessment", "where": {"expires": null}}
      """
    Then the results are "assessment/2"
    When the agent calls "find" with:
      """
      {"type": "assessment", "where": {"expires!=": null}}
      """
    Then the results are "assessment/10"

  @spec:time-and-order
  Scenario: An assessment is placed in time by its own date, not by when it was written
    Given an assessment "Tide tables lag a week" with:
      """
      {"id": "2", "fields": {"date": "2025-02-01"}}
      """
    And an assessment "Cranes are rated too low" with:
      """
      {"id": "10", "fields": {"date": "2026-10-15"}}
      """
    When the agent calls "find" with:
      """
      {"type": "assessment", "where": {"date>=": "2026-01"}}
      """
    Then the results are "assessment/10"
    When the agent calls "find" with:
      """
      {"type": "assessment", "order": "-when"}
      """
    Then the results are "assessment/10, assessment/2"

  @bug:a2kay-lsdg.27 @spec:time-and-order
  Scenario: Tasks with no due date sort last by when, ascending and descending, and still say what stood in for it
    Given a task "Undated first" with:
      """
      {"id": "1", "parent": "project/7"}
      """
    And a task "Due in March" with:
      """
      {"id": "2", "parent": "project/7", "fields": {"due": "2027-03-01"}}
      """
    And a task "Due in January" with:
      """
      {"id": "3", "parent": "project/7", "fields": {"due": "2027-01-15"}}
      """
    And a task "Undated second" with:
      """
      {"id": "4", "parent": "project/7"}
      """
    When the agent calls "find" with:
      """
      {"type": "task", "order": "when"}
      """
    Then the results are "task/3, task/2, task/1, task/4"
    And the result field "items.2.when_source" is "created"
    And the result field "items.0.when_source" is not set
    When the agent calls "find" with:
      """
      {"type": "task", "order": "-when"}
      """
    Then the results are "task/2, task/3, task/1, task/4"
    When the agent calls "find" with:
      """
      {"type": "task", "order": "when", "limit": 3}
      """
    Then the results are "task/3, task/2, task/1"
    When the agent calls "find" with:
      """
      {"type": "task", "order": "when", "limit": 3, "cursor": "$next_cursor"}
      """
    Then the results are "task/4"
    When the agent calls "find" with:
      """
      {"type": "task", "where": {"due<": "2027-02-01"}}
      """
    Then the results are "task/3"
    When the agent calls "find" with:
      """
      {"type": ["task", "decision"], "order": "when"}
      """
    Then the result field "items.*.ref" contains "task/3"

  @bug:a2kay-p0h0.97
  Scenario: A negative limit is refused
    When the agent calls "find" with:
      """
      {"type": "decision", "limit": -1}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.argument" is "limit"

  @bug:a2kay-6x01.8
  Scenario: A filter on a field some kinds lack names those kinds, and an empty page echoes how the filter was read
    When the agent calls "find" with:
      """
      {"type": ["decision", "project"], "where": {"date>=": "2026-08"}}
      """
    Then the results are "decision/3, decision/4"
    And the result field "undeclared.date" is "project"
    And the result field "filter" is not set
    When the agent calls "find" with:
      """
      {"where": {"date>=": "2026-08"}}
      """
    Then the result field "undeclared.date" contains "person"
    And the result field "undeclared.date" contains "project"
    When the agent calls "find" with:
      """
      {"type": "decision", "parent": "Harbor migration", "where": {"date>=": "2026-09", "status": "@live", "decided_by": "Robin Vale"}}
      """
    Then nothing is found
    And the result matches:
      """
      {"total": 0, "filter": {"type": "decision", "parent": "project/7", "where": ["date >= 2026-09-01", "status in tentative, accepted", "decided_by = person/robin"]}}
      """
    And the result field "undeclared" is not set

  @bug:a2kay-p0h0.20
  Scenario: An unknown filter field or order key is refused with the ones that exist
    When the agent calls "find" with:
      """
      {"type": "decision", "where": {"mood": "calm"}}
      """
    Then the call is refused with "invalid_filter"
    And the refusal suggests "status"
    When the agent calls "find" with:
      """
      {"type": "decision", "order": "-priority"}
      """
    Then the call is refused with "bad_order"
    And the refusal suggests "date"

  @bug:a2kay-6el
  Scenario: Paging to the end misses nothing when another session deletes mid-way
    When the agent calls "find" with:
      """
      {"type": "decision", "limit": 2}
      """
    Then the results are "decision/1, decision/2"
    When someone else calls "delete" with:
      """
      {"ref": "decision/1"}
      """
    And the agent calls "find" with:
      """
      {"type": "decision", "limit": 2, "cursor": "$next_cursor"}
      """
    Then the results are "decision/3, decision/4"
    And the result field "next_cursor" is not set

  Scenario: A cursor resumes only the query that returned it
    When the agent calls "find" with:
      """
      {"type": "decision", "limit": 2}
      """
    And the agent calls "find" with:
      """
      {"type": "assessment", "limit": 2, "cursor": "$next_cursor"}
      """
    Then the call is refused with "cursor_mismatch"

  @bug:a2kay-6cwt.24
  Scenario: A cursor the server no longer holds is expired, and a page of a find carries a short one
    When the agent calls "find" with:
      """
      {"type": "decision", "limit": 2}
      """
    Then the result field "next_cursor" starts with "k4."
    When the server stops
    And the server starts
    And the agent calls "find" with:
      """
      {"type": "decision", "limit": 2, "cursor": "$next_cursor"}
      """
    Then the call is refused with "cursor_expired"
    And the refusal field "hint" contains "first page"
