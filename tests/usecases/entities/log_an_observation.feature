@agent @spec:observation-kind @spec:entity-crud @spec:validation-service
Feature: Log an observation
  An agent logs what someone said, did or measured on a date, citing the record it came from,
  so an assessment can later rest on it. The server files it under the month it happened, points
  at the near matches it already holds, and never merges or refuses on similarity.

  Background:
    Given a fresh vault served over MCP
    And a person "Robin Vale" with:
      """
      {"id": "robin"}
      """
    And a person "Sam Okafor" with:
      """
      {"id": "sam"}
      """
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a source "Tide report" with:
      """
      {"id": "tide-report"}
      """
    And a source "Berth survey" with:
      """
      {"id": "berth-survey"}
      """

  Scenario: The agent logs an observation from a source and it is filed under the month it happened
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "nature": "measured", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the result field "ref" is "observation/robin-gauge-3-reads-40-cm-high"
    And the vault holds "Projects/7/observations/2026/10/robin-gauge-3-reads-40-cm-high.md"
    And the entity "observation/robin-gauge-3-reads-40-cm-high" matches:
      """
      {"fields": {"nature": "measured", "attributed_to": [{"ref": "person/robin"}], "derived_from": [{"ref": "source/tide-report"}]}}
      """

  Scenario: An observation with no project is filed under Observations by month
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Sam prefers calls before ten", "fields": {"date": "2026-11-03", "nature": "said", "attributed_to": ["person/sam"], "about": ["person/sam"], "derived_from": ["source/berth-survey"]}, "body": "## Observed\nSam asked for calls before ten.\n"}
      """
    Then the vault holds "Observations/2026/11/sam-prefers-calls-before-ten.md"

  Scenario: An observation that names no source is refused with how to cite one
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"]}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "required_field", "field": "derived_from"}]}}
      """
    And the refusal field "message" contains "derived_from or source_lost"
    And the refusal field "message" contains "cite the record it came from"
    And the refusal field "message" contains "file the dictation as an inbox item or doc first"
    And the refusal field "message" contains "source_lost, a short plain-text reason"

  Scenario: An observation whose source is lost says so and is written
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "source_lost": "Archive research fact; the gauge log was never recorded"}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the result field "ref" is "observation/robin-gauge-3-reads-40-cm-high"
    And the entity "observation/robin-gauge-3-reads-40-cm-high" matches:
      """
      {"fields": {"source_lost": "Archive research fact; the gauge log was never recorded"}}
      """

  Scenario: An observation that cites a source and says it is lost is refused
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"], "source_lost": "gauge log lost"}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "exactly one of derived_from or source_lost"
    And the refusal field "message" contains "if you have a source, cite it"

  Scenario: A source that is not a record is refused with the kinds that are
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "derived_from": ["project/7"]}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the call is refused with "link_target_kind"
    And the refusal matches:
      """
      {"details": {"field": "derived_from", "actual_kind": "project", "accepted_kinds": ["conversation", "doc", "experiment", "inbox", "journal", "source"]}}
      """

  Scenario: The same speaker saying it again lands beside the earlier one, which the agent updates instead
    Given an observation "Robin: gauge 3 reads 40 cm high" with:
      """
      {"id": "gauge-high", "parent": "project/7", "fields": {"date": "2026-10-09", "nature": "measured", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]}}
      """
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 still reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-20", "nature": "measured", "attributed_to": ["person/robin"], "derived_from": ["source/berth-survey"]}, "body": "## Observed\nStill 40 cm high.\n"}
      """
    Then the result field "candidates.0.ref" is "observation/gauge-high"
    And the result matches:
      """
      {"candidates": [{"ref": "observation/gauge-high", "date": "2026-10-09", "attributed_to": ["person/robin"], "shares": ["attributed_to", "parent"]}]}
      """
    And the result field "warnings" contains "near_duplicate: observation/gauge-high"
    And the result field "warnings" contains "add this record to its derived_from and set last_seen"
    And the entity "observation/gauge-high" matches:
      """
      {"fields": {"derived_from": [{"ref": "source/tide-report"}]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "observation/gauge-high", "add": {"derived_from": ["source/berth-survey"]}, "fields": {"last_seen": "2026-10-20"}}
      """
    Then the entity "observation/gauge-high" matches:
      """
      {"fields": {"date": "2026-10-09", "last_seen": "2026-10-20", "derived_from": [{"ref": "source/tide-report"}, {"ref": "source/berth-survey"}]}}
      """

  Scenario: Another speaker's same point is a new observation that restates the earlier one
    Given an observation "Robin: gauge 3 reads 40 cm high" with:
      """
      {"id": "gauge-high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]}}
      """
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Sam: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-12", "nature": "said", "attributed_to": ["person/sam"], "derived_from": ["source/berth-survey"], "restates": ["observation/gauge-high"]}, "body": "## Observed\nSam saw the same reading.\n"}
      """
    Then the result field "warnings" does not contain "near_duplicate"
    And the entity "observation/sam-gauge-3-reads-40-cm-high" matches:
      """
      {"fields": {"restates": [{"ref": "observation/gauge-high", "title": "Robin: gauge 3 reads 40 cm high"}]}}
      """
    When the agent calls "find" with:
      """
      {"type": "observation", "where": {"attributed_to": "person/sam"}}
      """
    Then the results are "observation/sam-gauge-3-reads-40-cm-high"

  Scenario: A title that leans on its context is written and warned
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: they moved the dredging to next week", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]}, "body": "## Observed\nThe dredging moved.\n"}
      """
    Then the result field "ref" is "observation/robin-they-moved-the-dredging-to-next-week"
    And the result field "warnings" contains "unresolved_deictic"
    And the result field "warnings" contains "next week"

  @bug:a2kay-wl94.8
  Scenario: A body holding backslash-quotes is written and warned, on create and on update, but not inside code
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: the gate is shut", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]}, "body": "## Observed\nRobin said \\\"shut\\\".\n"}
      """
    Then the result field "warnings" contains "escaped_quote"
    When the agent calls "update" with:
      """
      {"ref": "observation/robin-the-gate-is-shut", "body": "## Observed\nRobin said \\\"shut\\\" again.\n"}
      """
    Then the result field "warnings" contains "escaped_quote"
    When the agent calls "update" with:
      """
      {"ref": "observation/robin-the-gate-is-shut", "body": "## Observed\nRobin said `\\\"shut\\\"`.\n"}
      """
    Then the result field "warnings" does not contain "escaped_quote"

  Scenario: Changing an observation's date does not move its file
    Given an observation "Robin: gauge 3 reads 40 cm high" with:
      """
      {"id": "gauge-high", "parent": "project/7", "fields": {"date": "2026-10-09", "derived_from": ["source/tide-report"]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "observation/gauge-high", "fields": {"date": "2026-11-02"}}
      """
    Then the vault holds "Projects/7/observations/2026/10/gauge-high.md"
    And the vault holds no "Projects/7/observations/2026/11"
