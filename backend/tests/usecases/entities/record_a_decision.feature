@agent @spec:entity-crud @spec:id-links @spec:ontology-engine @spec:validation-service
Feature: Record a decision and link it to what it chose
  An agent records a choice the team made, linked to the option it chose and the assessments it
  rests on, so a later reader can walk from the decision to why.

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
    And an option "Use tide gauges" with:
      """
      {"id": "9", "parent": "project/7"}
      """
    And an assessment "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7"}
      """
    And an assessment "Gauges are cheap" with:
      """
      {"id": "32", "parent": "project/7"}
      """

  Scenario: The agent records a decision, then adds evidence to it
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt tide gauges", "parent": "project/7", "fields": {"source_lost": "fixture", "chooses": ["option/9"], "evidence": ["assessment/31"], "decided_by": "person/robin"}, "body": "Notes on Adopt tide gauges.\n"}
      """
    Then the result field "ref" is "decision/1"
    And the entity "decision/1" matches:
      """
      {
        "fields": {
          "status": "accepted",
          "chooses": [{"ref": "option/9", "title": "Use tide gauges"}],
          "evidence": [{"ref": "assessment/31", "title": "Tide tables are wrong"}]
        }
      }
      """
    And the entity "option/9" matches:
      """
      {"links": [{"dir": "in", "ref": "decision/1", "edge": "chooses"}]}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "add": {"evidence": ["assessment/32"]}}
      """
    Then the result field "members.evidence" is "assessment/31, assessment/32"

  @bug:a2kay-3sa
  Scenario: A decision's ref is its number, not its padded file name
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt tide gauges", "parent": "project/7", "fields": {"source_lost": "fixture", "decided_by": "person/robin"}, "body": "Notes on Adopt tide gauges.\n"}
      """
    Then the result field "ref" is "decision/1"
    And the entity "decision/1" field "ancestors.-1.ref" is "project/7"
    When the agent calls "find" with:
      """
      {"type": "decision", "parent": "project/7"}
      """
    Then the results are "decision/1"

  Scenario: A newer decision supersedes the old one
    Given a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"chooses": ["option/9"], "decided_by": "person/robin"}}
      """
    And a decision "Adopt buoys" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "fields": {"status": "superseded", "superseded_by": "decision/2"}}
      """
    Then the entity "decision/1" matches:
      """
      {"fields": {"status": "superseded", "superseded_by": {"ref": "decision/2", "title": "Adopt buoys"}}}
      """

  @bug:a2kay-jvwe
  Scenario: A decision retires an observation, and an assessment rests on a decision or challenges one, but evidence stays a record
    Given a decision "Adopt buoys" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    And an observation "Gauges drift" with:
      """
      {"id": "5", "parent": "project/7", "fields": {"date": "2026-10-01", "source_lost": "fixture"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "observation/5", "fields": {"status": "superseded", "superseded_by": "decision/1"}}
      """
    Then the entity "observation/5" matches:
      """
      {"fields": {"status": "superseded", "superseded_by": {"ref": "decision/1", "title": "Adopt buoys"}}}
      """
    When the agent calls "update" with:
      """
      {"ref": "assessment/31", "add": {"depends_on": ["decision/1"], "contradicts": ["decision/1", "observation/5"]}}
      """
    When the agent calls "find" with:
      """
      {"backlinks_of": "decision/1", "edge": "contradicts"}
      """
    Then the results are "assessment/31"
    When the agent calls "find" with:
      """
      {"backlinks_of": "observation/5", "edge": "contradicts"}
      """
    Then the results are "assessment/31"
    When the agent calls "find" with:
      """
      {"backlinks_of": "decision/1", "edge": "depends_on"}
      """
    Then the results are "assessment/31"
    When the agent calls "update" with:
      """
      {"ref": "assessment/31", "add": {"evidence": ["decision/1"]}}
      """
    Then the call is refused with "link_target_kind"

  Scenario: Superseded without the decision that replaced it is refused
    Given a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "fields": {"status": "superseded"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "required_field", "field": "superseded_by"}]}}
      """
    And the refusal field "details.kind" is "decision"
    And the entity "decision/1" matches:
      """
      {"fields": {"status": "accepted"}}
      """

  Scenario: A set sent in fields is refused with the way to change its members
    Given a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"evidence": ["assessment/31"], "decided_by": "person/robin"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "fields": {"evidence": ["assessment/32"]}}
      """
    Then the call is refused with "invalid_argument"
    And the refusal matches:
      """
      {"details": {"argument": "fields", "field": "evidence"}}
      """
    And the entity "decision/1" matches:
      """
      {"fields": {"evidence": [{"ref": "assessment/31", "title": "Tide tables are wrong"}]}}
      """

  @bug:a2kay-b8i1
  Scenario: The same link twice in a set is refused on create
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt tide gauges", "parent": "project/7", "fields": {"source_lost": "fixture", "evidence": ["assessment/31", "assessment/31"], "decided_by": "person/robin"}, "body": "Notes on Adopt tide gauges.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "duplicate_member", "field": "evidence"}]}}
      """
    When the agent calls "find" with:
      """
      {"type": "decision"}
      """
    Then nothing is found

  @bug:a2kay-70v
  Scenario: Emptying a required title is refused
    Given a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "title": ""}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "required_field", "field": "title"}]}}
      """
    And the entity "decision/1" field "title" is "Adopt tide gauges"

  Scenario: A status outside the kind's list is refused with the values it allows
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt tide gauges", "parent": "project/7", "fields": {"source_lost": "fixture", "status": "approved", "decided_by": "person/robin"}, "body": "Notes on Adopt tide gauges.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "invalid_status", "field": "status"}]}}
      """
    And the refusal matches:
      """
      {"details": {"findings": [{"field": "status", "allowed": ["tentative", "accepted", "superseded", "reversed"]}]}}
      """
    And the refusal field "details.kind" is "decision"
    And the refusal field "details.contract" contains "intro(kinds="
    And the refusal field "details.findings.0.spec.name" is "status"
    And the refusal is under 2048 bytes

  Scenario: A tentative decision is live until the owner accepts it
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt tide gauges", "parent": "project/7", "fields": {"source_lost": "fixture", "status": "tentative", "decided_by": "person/robin"}, "body": "Notes on Adopt tide gauges.\n"}
      """
    Then the entity "decision/1" matches:
      """
      {"fields": {"status": "tentative"}}
      """
    When the agent calls "find" with:
      """
      {"type": "decision", "where": {"status": "@live"}}
      """
    Then the results are "decision/1"
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "fields": {"status": "accepted"}}
      """
    Then the entity "decision/1" matches:
      """
      {"fields": {"status": "accepted"}}
      """

  Scenario: A decision names the person who made it
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt tide gauges", "parent": "project/7", "fields": {"source_lost": "fixture", "decided_by": "person/robin"}, "body": "Notes on Adopt tide gauges.\n"}
      """
    Then the entity "decision/1" matches:
      """
      {"fields": {"decided_by": {"ref": "person/robin", "title": "Robin Vale"}}}
      """
    And the entity "person/robin" matches:
      """
      {"links": [{"dir": "in", "ref": "decision/1", "edge": "decided_by"}]}
      """

  @bug:a2kay-6cwt.21
  Scenario: A link field's value is read once, in fields, and links lists only what fields do not hold, and not a mention of what a field holds
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt tide gauges", "parent": "project/7", "fields": {"source_lost": "fixture", "chooses": ["option/9"], "evidence": ["assessment/31"], "decided_by": "person/robin"}, "body": "Chosen with [[person/robin|Robin]].\n"}
      """
    Then the entity "decision/1" matches:
      """
      {
        "fields": {
          "decided_by": {"ref": "person/robin", "title": "Robin Vale"},
          "chooses": [{"ref": "option/9", "title": "Use tide gauges"}],
          "evidence": [{"ref": "assessment/31", "title": "Tide tables are wrong"}]
        }
      }
      """
    And the entity "decision/1" field "links" has 0 items
    And the entity "person/robin" matches:
      """
      {"links": [{"dir": "in", "ref": "decision/1", "edge": "decided_by"}]}
      """

  Scenario: A decision that names nobody is refused
    When the agent calls "create" with:
      """
      {"type": "decision", "fields": {"source_lost": "fixture"}, "title": "Adopt tide gauges", "parent": "project/7", "body": "Notes on Adopt tide gauges.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "required_field", "field": "decided_by"}]}}
      """

  Scenario Outline: The owner or a session is no one to name, on create and on update
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt tide gauges", "parent": "project/7", "fields": {"source_lost": "fixture", "decided_by": "<name>"}, "body": "Notes on Adopt tide gauges.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "invalid_value", "field": "decided_by"}]}}
      """
    And the refusal field "message" contains "file an option"
    Given a decision "Adopt buoys" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "fields": {"decided_by": "<name>"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "file an option"
    And the entity "decision/1" matches:
      """
      {"fields": {"decided_by": {"ref": "person/robin"}}}
      """

    Examples:
      | name    |
      | owner   |
      | session |

  Scenario: A decision carries the number people use for it under its project
    Given a project "Dock rebuild" with id "14" and body:
      """
      ## Plan
      Build the dock.
      """
    And a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    And a decision "Adopt buoys" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    And a decision "Pour the pier" with:
      """
      {"parent": "project/14", "fields": {"decided_by": "person/robin"}}
      """
    Then the entity "decision/2" field "handle" is "ADR 0002"
    And the entity "decision/3" field "handle" is "ADR 0001"
    When the agent calls "find" with:
      """
      {"type": "decision", "parent": "project/14"}
      """
    Then the results are "decision/3"

  Scenario: A handle written inside a project means that project's decision, and is stored as type/id
    Given a project "Dock rebuild" with id "14" and body:
      """
      ## Plan
      Build the dock.
      """
    And a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    And a decision "Pour the pier" with:
      """
      {"parent": "project/14", "fields": {"decided_by": "person/robin"}}
      """
    And a decision "Pour the deck" with:
      """
      {"parent": "project/14", "fields": {"decided_by": "person/robin"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/2", "fields": {"status": "superseded", "superseded_by": "ADR 0002"}}
      """
    Then the entity "decision/2" matches:
      """
      {"fields": {"superseded_by": {"ref": "decision/3", "title": "Pour the deck"}}}
      """

  Scenario: A handle written outside any project is ambiguous and the refusal lists type/id candidates
    Given a project "Dock rebuild" with id "14" and body:
      """
      ## Plan
      Build the dock.
      """
    And a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    And a decision "Pour the pier" with:
      """
      {"parent": "project/14", "fields": {"decided_by": "person/robin"}}
      """
    When the agent calls "create" with:
      """
      {"type": "inbox", "title": "Gauge idea", "fields": {"absorbed_into": "ADR 0001"}}
      """
    Then the call is refused with "ambiguous_ref"
    And the refusal matches:
      """
      {"details": {"candidates": [{"ref": "decision/1"}, {"ref": "decision/2"}]}}
      """

  Scenario: Moving a decision to another project keeps its id and gives it a new handle
    Given a project "Dock rebuild" with id "14" and body:
      """
      ## Plan
      Build the dock.
      """
    And a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    And a decision "Pour the pier" with:
      """
      {"parent": "project/14", "fields": {"decided_by": "person/robin"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "parent": "project/14"}
      """
    Then the entity "decision/1" field "handle" is "ADR 0002"
    And the entity "decision/1" field "ancestors.-1.ref" is "project/14"

  @bug:a2kay-6x01.4
  Scenario: A label that names the target's kind or source is refused with the target's names and both fixes
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt tide gauges", "parent": "project/7", "fields": {"source_lost": "fixture", "decided_by": "person/robin"}, "body": "Rests on [[assessment/32|observation]] and [[assessment/31|WBS]].\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [
        {"check": "link_label_mismatch", "field": "body", "target": "assessment/32", "label": "observation", "names": ["Gauges are cheap"]},
        {"check": "link_label_mismatch", "field": "body", "target": "assessment/31", "label": "WBS", "names": ["Tide tables are wrong"]}
      ]}}
      """
    And the refusal field "message" contains "shares a word with one"
    And the refusal field "message" contains "Use one of its names, or add 'WBS' to assessment/31's aliases"
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt tide gauges", "parent": "project/7", "fields": {"source_lost": "fixture", "decided_by": "person/robin"}, "body": "Rests on [[assessment/32|Gauges are cheap]].\n"}
      """
    Then the result field "ref" is "decision/1"

  @bug:a2kay-ba8o.13
  Scenario: A label that shares a word of the target's title is accepted, whatever its other words
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt tide gauges", "parent": "project/7", "fields": {"source_lost": "fixture", "decided_by": "person/robin"}, "body": "Rests on [[assessment/32|cheap gauges]] and [[assessment/31|tide verdict]].\n"}
      """
    Then the result field "ref" is "decision/1"

  @bug:a2kay-6x01.11
  Scenario: A link to a decision not written yet waits and binds when the decision appears
    Given a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "fields": {"status": "superseded", "superseded_by": "decision/2"}}
      """
    Then the result field "warnings" contains "unbound_link: superseded_by holds 'decision/2', which is not created yet"
    Given a decision "Adopt buoys" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    Then the entity "decision/1" matches:
      """
      {"fields": {"superseded_by": {"ref": "decision/2", "title": "Adopt buoys"}}}
      """

  Scenario: An alias another decision of the project already answers to is refused, naming it
    Given a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    And a decision "Adopt buoys" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/2", "add": {"aliases": ["ADR 0001"]}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "duplicate_alias", "name": "ADR 0001", "existing": ["decision/1"]}]}}
      """

  @bug:a2kay-6x01.29
  Scenario: Removing an alias a link is labelled with is refused, naming the link and the ways out, on update and in a batch
    Given an assessment "Tide verdict" with:
      """
      {"id": "40", "parent": "project/7", "fields": {"aliases": ["WBS"]}}
      """
    And a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"source_lost": "fixture", "decided_by": "person/robin"}, "body": "Rests on [[assessment/40|WBS]].\n"}
      """
    When the agent calls "update" with:
      """
      {"ref": "assessment/40", "remove": {"aliases": ["WBS"]}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "link_label_mismatch", "target": "assessment/40", "label": "WBS", "used_by": "decision/1", "in": "body"}]}}
      """
    And the refusal field "message" contains "decision/1 body: [[assessment/40|WBS]]"
    And the refusal field "message" contains "Relabel that link"
    And the refusal field "message" contains "keep 'WBS' in its aliases"
    When the agent calls "update" with:
      """
      {"ref": "assessment/40", "fields": {"aliases": ["Other"]}, "replace": ["aliases"]}
      """
    Then the call is refused with "validation_failed"
    When the agent calls "update" with:
      """
      {"items": [{"ref": "assessment/40", "remove": {"aliases": ["WBS"]}}]}
      """
    Then the result field "results.0.code" is "validation_failed"
    And the result field "results.0.message" contains "Relabel that link"
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "body": "Rests on [[assessment/40|Tide verdict]].\n"}
      """
    And the agent calls "update" with:
      """
      {"ref": "assessment/40", "remove": {"aliases": ["WBS"]}}
      """
    Then the result field "ref" is "assessment/40"

  Scenario Outline: A judgement that names no record and does not say it is lost is refused, on every kind
    When the agent calls "create" with:
      """
      {"type": "<kind>", "title": "Judge it", "parent": "project/7", "fields": {<own>}, "body": "Notes.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "required_field", "field": "<first>"}]}}
      """
    And the refusal field "message" contains "source_lost"
    And the refusal field "message" contains "feedback"

    Examples:
      | kind       | own                                          | first         |
      | decision   | "decided_by": "person/robin"                 | derived_from  |
      | question   | "kind": "blocking"                           | derived_from  |
      | assessment | "status": "open"                              | evidence      |
      | option     | "status": "proposed"                         | evidence      |

  Scenario Outline: A judgement that cites its record, or says it is lost, is written
    Given a source "Tide log" with:
      """
      {"id": "tide-log"}
      """
    When the agent calls "create" with:
      """
      {"type": "<kind>", "title": "Judge it", "parent": "project/7", "fields": {<own>, <record>}, "body": "Notes.\n"}
      """
    Then the result field "ref" contains "<kind>/"

    Examples:
      | kind       | own                          | record                                 |
      | decision   | "decided_by": "person/robin" | "derived_from": ["source/tide-log"]    |
      | decision   | "decided_by": "person/robin" | "source_lost": "said in a hallway"     |
      | question   | "kind": "blocking"           | "derived_from": ["source/tide-log"]    |
      | question   | "kind": "blocking"           | "source_lost": "asked in a hallway"    |
      | assessment | "status": "open"              | "derived_from": ["source/tide-log"]    |
      | assessment | "status": "open"              | "source_lost": "stated in a hallway"   |
      | option     | "status": "proposed"         | "derived_from": ["source/tide-log"]    |
      | option     | "status": "proposed"         | "source_lost": "raised in a hallway"   |

  Scenario Outline: A judgement that cites a record and also says it is lost is refused, on every kind
    Given a source "Tide log" with:
      """
      {"id": "tide-log"}
      """
    When the agent calls "create" with:
      """
      {"type": "<kind>", "title": "Judge it", "parent": "project/7", "fields": {<own>, "derived_from": ["source/tide-log"], "source_lost": "gone"}, "body": "Notes.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "invalid_value", "field": "source_lost"}]}}
      """

    Examples:
      | kind        | own                          |
      | observation | "date": "2026-10-09"         |
      | decision   | "decided_by": "person/robin" |
      | question   | "kind": "blocking"           |
      | assessment | "status": "open"              |
      | option     | "status": "proposed"         |

  @bug:a2kay-ba8o.31
  Scenario Outline: A question that rests on what it blocks or the positions it weighs needs no record
    When the agent calls "create" with:
      """
      {"type": "question", "title": "Which gauge do we trust?", "parent": "project/7", "fields": {"kind": "<kind>", <anchor>}, "body": "Notes.\n"}
      """
    Then the result field "ref" contains "question/"

    Examples:
      | kind     | anchor                       |
      | blocking | "blocks": ["assessment/31"]  |
      | tension  | "positions": ["assessment/31"] |

  @bug:a2kay-ba8o.31
  Scenario: A question that rests on what it blocks may not also cite a record and say it is lost
    Given a source "Tide log" with:
      """
      {"id": "tide-log"}
      """
    When the agent calls "create" with:
      """
      {"type": "question", "title": "Which gauge do we trust?", "parent": "project/7", "fields": {"kind": "blocking", "blocks": ["assessment/31"], "derived_from": ["source/tide-log"], "source_lost": "gone"}, "body": "Notes.\n"}
      """
    Then the call is refused with "validation_failed"

  Scenario: Evidence stands in for a record on an assessment and an option, not on a decision
    Given an observation "Gauge 3 drifted" with:
      """
      {"id": "gauge-drift", "parent": "project/7", "fields": {"date": "2026-09-01", "source_lost": "fixture"}}
      """
    When the agent calls "create" with:
      """
      {"type": "assessment", "title": "Gauges drift", "parent": "project/7", "fields": {"evidence": ["observation/gauge-drift"]}, "body": "Notes.\n"}
      """
    Then the result field "ref" contains "assessment/"
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Replace gauges", "parent": "project/7", "fields": {"decided_by": "person/robin", "evidence": ["assessment/31"]}, "body": "Notes.\n"}
      """
    Then the call is refused with "validation_failed"


  Scenario Outline: An excerpt of a record the entity does not cite is refused, on every kind that takes excerpts
    Given a source "Tide log" with:
      """
      {"id": "tide-log"}
      """
    And a source "Berth log" with:
      """
      {"id": "berth-log"}
      """
    When the agent calls "create" with:
      """
      {"type": "<kind>", "title": "Judge it", "parent": "project/7", "fields": {<own>, "derived_from": ["source/tide-log"], "excerpts": [{"record": "source/berth-log", "quote": "gauge 3"}]}, "body": "Notes.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "invalid_value", "field": "excerpts"}]}}
      """
    And the refusal field "message" contains "source/berth-log"
    And the refusal field "message" contains "derived_from"
    And the refusal field "message" contains "source/tide-log"

    Examples:
      | kind        | own                          |
      | observation | "date": "2026-10-09"         |
      | decision    | "decided_by": "person/robin" |
      | question    | "kind": "blocking"           |
      | assessment  | "status": "open"              |
      | option      | "status": "proposed"         |
      | task        | "status": "proposed"         |

  Scenario: An assessment quotes a record it rests on as evidence or counter-evidence, and the quote is checked against it
    Given a local file "pegel-call.transcript.md" containing:
      """
      [00:04] S2: Pegel drei zeigt vierzig Zentimeter zu hoch.
      """
    And a conversation "Gauge call" with:
      """
      {"id": "2026-10-09_09-00-00Z", "fields": {"started_at": "2026-10-09T09:00:00Z"}, "body": "## Summary\nGauge 3 is high.\n", "attach": {"local_file": "pegel-call.transcript.md", "role": "transcript"}}
      """
    And a source "Tide log" with:
      """
      {"id": "tide-log"}
      """
    When the agent calls "create" with:
      """
      {"type": "assessment", "title": "Gauge 3 reads high", "parent": "project/7", "fields": {"evidence": ["conversation/2026-10-09_09-00-00Z"], "counter_evidence": ["source/tide-log"], "excerpts": [{"record": "conversation/2026-10-09_09-00-00Z", "at": "0:04", "quote": "Pegel drei zeigt vierzig Zentimeter zu hoch.", "lang": "de"}, {"record": "source/tide-log", "quote": "gauge 3"}]}, "body": "Notes.\n"}
      """
    Then the result field "ref" contains "assessment/"
    And the result field "warnings" does not contain "quote_not_found"
    And the result field "warnings" does not contain "excerpt_missing"
    When the agent calls "create" with:
      """
      {"type": "assessment", "title": "Gauge 4 reads high", "parent": "project/7", "fields": {"evidence": ["conversation/2026-10-09_09-00-00Z"], "excerpts": [{"record": "conversation/2026-10-09_09-00-00Z", "quote": "Gauge four reads high."}]}, "body": "Notes.\n"}
      """
    Then the result field "warnings" contains "quote_not_found: conversation/2026-10-09_09-00-00Z"

  @bug:a2kay-ptj9.8
  Scenario Outline: Two excerpts of one record are two index nodes, each found by its quote, on every kind that takes excerpts
    Given a local file "pegel-call.transcript.md" containing:
      """
      [00:04] S2: Pegel drei zeigt vierzig Zentimeter zu hoch.
      [00:09] S2: Pegel drei zeigt vierzig Zentimeter zu hoch, sagt der Hafenmeister.
      """
    And a conversation "Gauge call" with:
      """
      {"id": "2026-10-09_09-00-00Z", "fields": {"started_at": "2026-10-09T09:00:00Z"}, "body": "## Summary\nGauge 3 is high.\n", "attach": {"local_file": "pegel-call.transcript.md", "role": "transcript"}}
      """
    When the agent calls "create" with:
      """
      {"type": "<kind>", "title": "Judge it", "parent": "project/7", "fields": {<own>, "derived_from": ["conversation/2026-10-09_09-00-00Z"], "excerpts": [{"record": "conversation/2026-10-09_09-00-00Z", "at": "0:04", "quote": "vierzig Zentimeter zu hoch"}, {"record": "conversation/2026-10-09_09-00-00Z", "at": "0:09", "quote": "sagt der Hafenmeister"}]}, "body": "Notes.\n"}
      """
    And the agent finds "vierzig"
    Then "<ref>" is among the results
    When the agent finds "Hafenmeister"
    Then "<ref>" is among the results

    Examples:
      | kind        | own                           | ref           |
      | observation | "date": "2026-10-09"          | observation/judge-it |
      | decision    | "decided_by": "person/robin"  | decision/1    |
      | question    | "kind": "blocking"            | question/1    |
      | assessment  | "status": "open"              | assessment/33  |
      | option      | "status": "proposed"          | option/10      |
      | task        | "status": "proposed"          | task/1         |

  @spec:ontology-engine
  Scenario: A commitment said in two calls holds an excerpt for each saying, and every quote is found
    Given a local file "first.transcript.md" containing:
      """
      [20:31] S1: I will send Robin the berth plan by Friday.
      [21:20] S1: Friday, the twelfth, is the day for the berth plan.
      """
    And a local file "second.transcript.md" containing:
      """
      [00:05] S1: The berth plan is unchanged, Robin.
      """
    And a conversation "First call" with:
      """
      {"id": "2026-01-05_10-00-00Z", "fields": {"started_at": "2026-01-05T10:00:00Z"}, "body": "## Summary\nBerth plan.\n", "attach": {"local_file": "first.transcript.md", "role": "transcript"}}
      """
    And a conversation "Second call" with:
      """
      {"id": "2026-01-12_10-00-00Z", "fields": {"started_at": "2026-01-12T10:00:00Z"}, "body": "## Summary\nBerth plan again.\n", "attach": {"local_file": "second.transcript.md", "role": "transcript"}}
      """
    When the agent calls "create" with:
      """
      {"type": "task", "title": "Send the berth plan", "parent": "project/7", "fields": {"status": "proposed", "derived_from": ["conversation/2026-01-05_10-00-00Z", "conversation/2026-01-12_10-00-00Z"], "excerpts": [{"record": "conversation/2026-01-05_10-00-00Z", "at": "20:31", "quote": "send Robin the berth plan by Friday"}, {"record": "conversation/2026-01-05_10-00-00Z", "at": "21:20", "quote": "Friday, the twelfth"}, {"record": "conversation/2026-01-12_10-00-00Z", "at": "0:05", "quote": "berth plan is unchanged"}]}, "body": "Notes.\n"}
      """
    Then the result field "ref" contains "task/"
    And the result field "warnings" does not contain "quote_not_found"
    When the agent finds "Robin"
    Then "task/1" is among the results
    When the agent finds "unchanged"
    Then "task/1" is among the results
    When the agent finds "twelfth"
    Then "task/1" is among the results

  Scenario: Evidence is not demanded an excerpt: only a record the entity was stated in is
    Given a local file "pegel-call.transcript.md" containing:
      """
      [00:04] S2: Pegel drei zeigt vierzig Zentimeter zu hoch.
      """
    And a conversation "Gauge call" with:
      """
      {"id": "2026-10-09_09-00-00Z", "fields": {"started_at": "2026-10-09T09:00:00Z"}, "body": "## Summary\nGauge 3 is high.\n", "attach": {"local_file": "pegel-call.transcript.md", "role": "transcript"}}
      """
    When the agent calls "create" with:
      """
      {"type": "assessment", "title": "Gauge 3 reads high", "parent": "project/7", "fields": {"evidence": ["conversation/2026-10-09_09-00-00Z"]}, "body": "Notes.\n"}
      """
    Then the result field "ref" contains "assessment/"
    And the result field "warnings" does not contain "excerpt_missing"

  Scenario Outline: An excerpt position that reads as no known form is refused, and the right forms are written
    Given a source "Tide log" with:
      """
      {"id": "tide-log"}
      """
    When the agent calls "create" with:
      """
      {"type": "<kind>", "title": "Judge it", "parent": "project/7", "fields": {<own>, "derived_from": ["source/tide-log"], "excerpts": [{"record": "source/tide-log", "at": "<at>"}]}, "body": "Notes.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "invalid_value", "field": "excerpts"}]}}
      """
    And the refusal field "message" contains "H:MM:SS"
    And the refusal field "message" contains "#n"
    And the refusal field "message" contains "p.n"
    And the refusal field "message" contains "Ln-m"
    And the refusal field "message" contains "@sha"
    When the agent calls "create" with:
      """
      {"type": "<kind>", "title": "Judge it again", "parent": "project/7", "fields": {<own>, "derived_from": ["source/tide-log"], "excerpts": [{"record": "source/tide-log", "at": "<good>"}]}, "body": "Notes.\n"}
      """
    Then the result field "ref" contains "<kind>/"

    Examples:
      | kind        | own                          | at         | good    |
      | observation | "date": "2026-10-09"         | 12 minutes | 1:02:33 |
      | decision    | "decided_by": "person/robin" | 25:61:00   | 4:07    |
      | question    | "kind": "blocking"           | #          | #12     |
      | assessment  | "status": "open"              | p.x        | p.3     |
      | option      | "status": "proposed"         | 12         | p.14    |
      | observation | "date": "2026-10-09"         | lines 2-3  | L246-263 |
      | observation | "date": "2026-10-09"         | @xyz       | @a1b2c3d:L10-12 |

  Scenario: Excerpts are changed by an update and a bad one is refused there too
    Given a source "Tide log" with:
      """
      {"id": "tide-log"}
      """
    And a decision "Adopt buoys" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin", "derived_from": ["source/tide-log"]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "fields": {"excerpts": [{"record": "source/tide-log", "at": "p.3", "quote": "gauge 3"}]}}
      """
    Then the entity "decision/1" matches:
      """
      {"fields": {"excerpts": [{"record": {"ref": "source/tide-log"}, "at": "p.3", "quote": "gauge 3"}]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "fields": {"excerpts": [{"record": "source/tide-log", "at": "page three"}]}}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "p.n"

  @bug:a2kay-6x01.28
  Scenario: An alias that hides a name outside the project is refused, and goes through when the entity says it is intended
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt buoys", "parent": "project/7", "fields": {"source_lost": "fixture", "decided_by": "person/robin", "aliases": ["Harbor migration"]}, "body": "Notes on Adopt buoys.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "shadowed_name", "name": "Harbor migration", "hides": ["project/7"]}]}}
      """
    And the refusal field "message" contains "add 'Harbor migration' to shadows"
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt buoys", "parent": "project/7", "fields": {"source_lost": "fixture", "decided_by": "person/robin", "aliases": ["Harbor migration"], "shadows": ["harbor migration"]}, "body": "Notes on Adopt buoys.\n"}
      """
    Then the result field "ref" is "decision/1"
    And the entity "decision/1" matches:
      """
      {"fields": {"aliases": ["Harbor migration"], "shadows": ["harbor migration"]}}
      """

  @bug:a2kay-6x01.28
  Scenario Outline: Adding a hiding alias to a decision is refused whichever way the update spells it, and the escape is read from the same call
    Given a decision "Adopt buoys" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    And the agent has read "decision/1"
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "version": "$version_read", <alias>}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "shadowed_name", "name": "Harbor migration", "hides": ["project/7"]}]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "version": "$version_read", <escaped>}
      """
    Then the entity "decision/1" matches:
      """
      {"fields": {"aliases": ["Harbor migration"], "shadows": ["Harbor migration"]}}
      """

    Examples:
      | alias                                                               | escaped                                                                                                               |
      | "add": {"aliases": ["Harbor migration"]}                            | "add": {"aliases": ["Harbor migration"], "shadows": ["Harbor migration"]}                                             |
      | "fields": {"aliases": ["Harbor migration"]}, "replace": ["aliases"] | "fields": {"aliases": ["Harbor migration"], "shadows": ["Harbor migration"]}, "replace": ["aliases", "shadows"]       |

  @bug:a2kay-6x01.28
  Scenario: A batch refuses only the item that hides a name, in create and in update alike
    When the agent calls "create" with:
      """
      {
        "type": "decision", "parent": "project/7", "fields": {"source_lost": "fixture", "decided_by": "person/robin"},
        "items": [
          {"title": "Adopt buoys", "fields": {"aliases": ["Harbor migration"]}, "body": "Notes.\n"},
          {"title": "Adopt gauges", "fields": {"aliases": ["Gauge choice"]}, "body": "Notes.\n"},
          {"title": "Adopt lamps", "fields": {"aliases": ["Harbor migration"], "shadows": ["Harbor migration"]}, "body": "Notes.\n"}
        ]
      }
      """
    Then the result field "results.0.code" is "validation_failed"
    And the result field "results.1.ref" is "decision/1"
    And the result field "results.2.ref" is "decision/2"
    When the agent calls "update" with:
      """
      {"items": [
        {"ref": "decision/1", "add": {"aliases": ["Robin Vale"]}},
        {"ref": "decision/2", "add": {"aliases": ["Lamp choice"]}}
      ]}
      """
    Then the result field "results.0.code" is "validation_failed"
    And the result field "results.0.message" contains "add 'Robin Vale' to shadows"
    And the result field "results.1.ref" is "decision/2"

  @bug:a2kay-6x01.28
  Scenario: A name the entity already lists in shadows is not judged again, and a name it lacks still is, when an update replaces its aliases
    Given the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt buoys", "parent": "project/7", "fields": {"source_lost": "fixture", "decided_by": "person/robin", "shadows": ["Harbor migration"]}, "body": "Notes.\n"}
      """
    And the agent has read "decision/1"
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "version": "$version_read", "fields": {"aliases": ["Harbor migration", "Robin Vale"]}, "replace": ["aliases"]}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "shadowed_name", "name": "Robin Vale", "hides": ["person/robin"]}]}}
      """
    And the refusal field "message" does not contain "Harbor migration"
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "version": "$version_read", "fields": {"aliases": ["Harbor migration", "Robin Vale"], "shadows": ["Harbor migration", "Robin Vale"]}, "replace": ["aliases", "shadows"]}
      """
    Then the entity "decision/1" matches:
      """
      {"fields": {"aliases": ["Harbor migration", "Robin Vale"]}}
      """

  @bug:a2kay-6x01.28
  Scenario: A rename that keeps the old title as an alias is refused when that title hides a name, and goes through with the escape
    Given a source "Buoy plan" with:
      """
      {"id": "buoy-plan"}
      """
    And a decision "Buoy plan" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    And a decision "Adopt buoys" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}, "body": "Follows [[Buoy plan]].\n"}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "title": "Buoy plan, second draft"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "shadowed_name", "name": "Buoy plan", "hides": ["source/buoy-plan"]}]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "title": "Buoy plan, second draft", "add": {"shadows": ["Buoy plan"]}}
      """
    Then the entity "decision/1" field "title" is "Buoy plan, second draft"

  @bug:a2kay-6x01.28
  Scenario: A decision whose numbered handle would hide a name outside is refused on create and on move, and goes through with the escape
    Given a source "ADR 0002" with:
      """
      {"id": "adr-two"}
      """
    And a project "Pier works" with id "14" and body:
      """
      ## Plan
      Build the pier.
      """
    And a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"decided_by": "person/robin"}}
      """
    And a decision "Pour the pier" with:
      """
      {"parent": "project/14", "fields": {"decided_by": "person/robin"}}
      """
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Pave the pier", "parent": "project/14", "fields": {"source_lost": "fixture", "decided_by": "person/robin"}, "body": "Notes.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "shadowed_name", "name": "ADR 0002", "hides": ["source/adr-two"]}]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "parent": "project/14"}
      """
    Then the call is refused with "validation_failed"
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "parent": "project/14", "add": {"shadows": ["ADR 0002"]}}
      """
    Then the entity "decision/1" field "handle" is "ADR 0002"
