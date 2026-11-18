@agent @spec:entity-crud @spec:vault-history
Feature: Change or delete many entities in one call
  An agent correcting or retiring several entities sends them as one `update` or `delete` with `items`. Each
  item carries its own ref, version and arguments; what is said beside `items` is every item's default. Each
  item gets its own result or refusal and the rest still go through; the writes land as one commit.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a source "Tide log" with:
      """
      {"id": "tide-log"}
      """
    And an observation "Gauge 3 drifted" with:
      """
      {"id": "gauge", "parent": "project/7", "fields": {"date": "2026-09-01", "derived_from": ["source/tide-log"]}}
      """
    And an observation "Berth 2 flooded" with:
      """
      {"id": "berth", "parent": "project/7", "fields": {"date": "2026-09-02", "derived_from": ["source/tide-log"]}}
      """
    And an observation "Crane 4 idle" with:
      """
      {"id": "crane", "parent": "project/7", "fields": {"date": "2026-09-03", "derived_from": ["source/tide-log"]}}
      """

  @real_git
  Scenario: The agent changes three entities in one call, the shared value said once, and it lands as one commit
    When the agent calls "update" with:
      """
      {
        "fields": {"date": "2026-10-01"},
        "items": [
          {"ref": "observation/gauge"},
          {"ref": "observation/berth", "fields": {"date": "2026-10-02"}},
          {"ref": "observation/crane", "title": "Crane 4 stood idle"}
        ]
      }
      """
    Then the result field "results.*.ref" is "observation/gauge, observation/berth, observation/crane"
    And the result field "results.*.changed" is "true, true, true"
    And the entity "observation/gauge" matches:
      """
      {"fields": {"date": "2026-10-01"}}
      """
    And the entity "observation/berth" matches:
      """
      {"fields": {"date": "2026-10-02"}}
      """
    And the entity "observation/crane" matches:
      """
      {"title": "Crane 4 stood idle", "fields": {"date": "2026-10-01"}}
      """
    When the owner runs "git show -s --format=%(trailers:only,unfold) HEAD"
    Then the output contains "A2kay-Entity: kay://entity/observation/gauge"
    And the output contains "A2kay-Entity: kay://entity/observation/crane"

  Scenario: A stale version, an unknown ref and a malformed item refuse only themselves
    Given the agent has read "observation/gauge"
    And the agent calls "update" with:
      """
      {"ref": "observation/gauge", "fields": {"date": "2026-09-10"}}
      """
    When the agent calls "update" with:
      """
      {
        "fields": {"date": "2026-10-01"},
        "items": [
          {"ref": "observation/gauge", "version": "$version_read"},
          {"ref": "observation/berth"},
          {"ref": "observation/ghost", "version": "v1"},
          {"fields": {"date": "2026-10-03"}},
          {"ref": "observation/crane", "colour": "red"}
        ]
      }
      """
    Then the result field "results.0.code" is "version_conflict"
    And the result field "results.1.ref" is "observation/berth"
    And the result field "results.2.code" is "not_found"
    And the result field "results.3.code" is "invalid_argument"
    And the result field "results.3.message" contains "items[3]"
    And the result field "results.4.code" is "invalid_argument"
    And the result field "results.4.message" contains "colour"
    And the entity "observation/gauge" matches:
      """
      {"fields": {"date": "2026-09-10"}}
      """
    And the entity "observation/berth" matches:
      """
      {"fields": {"date": "2026-10-01"}}
      """
    And the entity "observation/crane" matches:
      """
      {"fields": {"date": "2026-09-03"}}
      """

  Scenario: A refused item carries the details a single call would, so its hint can be followed
    Given the agent has read "observation/gauge"
    And the agent calls "update" with:
      """
      {"ref": "observation/gauge", "fields": {"date": "2026-09-10"}}
      """
    And an assessment "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7", "fields": {"evidence": ["observation/crane"], "source_lost": "fixture"}}
      """
    When the agent calls "update" with:
      """
      {"fields": {"date": "2026-10-01"}, "items": [{"ref": "observation/gauge", "version": "$version_read"}]}
      """
    Then the result field "results.0.code" is "version_conflict"
    And the result field "results.0.details.current.fields.date" is "2026-09-10"
    When the agent calls "delete" with:
      """
      {"items": [{"ref": "observation/crane"}]}
      """
    Then the result field "results.0.code" is "referenced_required"
    And the result field "results.0.details.links.0.ref" is "assessment/31"

  Scenario: A default that is empty but present is applied, so the item is refused as a single call would be
    When the agent calls "update" with:
      """
      {"body": "", "items": [{"ref": "project/7"}]}
      """
    Then the result field "results.0.code" is "validation_failed"
    And the entity "project/7" field "body" contains "Move the harbor"

  Scenario: A link blocker deleted earlier in the batch unblocks the delete, a container before its child does not
    Given an assessment "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7", "fields": {"evidence": ["observation/crane"], "source_lost": "fixture"}}
      """
    When the agent calls "delete" with:
      """
      {"items": [{"ref": "project/7"}, {"ref": "assessment/31"}, {"ref": "observation/crane"}]}
      """
    Then the result field "results.0.code" is "referenced_required"
    And the result field "results.1.ref" is "assessment/31"
    And the result field "results.2.ref" is "observation/crane"

  Scenario: A force beside the items writes an item at a stale version
    Given the agent has read "observation/gauge"
    And the agent calls "update" with:
      """
      {"ref": "observation/gauge", "fields": {"date": "2026-09-10"}}
      """
    When the agent calls "update" with:
      """
      {"force": true, "items": [{"ref": "observation/gauge", "version": "$version_read", "fields": {"date": "2026-10-01"}}]}
      """
    Then the result field "results.0.changed" is "true"
    And the entity "observation/gauge" matches:
      """
      {"fields": {"date": "2026-10-01"}}
      """

  @real_git
  Scenario: The agent deletes entities in one call, one commit, and one still linked is refused alone
    Given an assessment "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7", "fields": {"evidence": ["observation/crane"], "source_lost": "fixture"}}
      """
    When the agent calls "delete" with:
      """
      {"items": [{"ref": "observation/gauge"}, {"ref": "observation/berth"}, {"ref": "observation/crane"}, {"ref": "observation/ghost"}]}
      """
    Then the result field "results.0.ref" is "observation/gauge"
    And the result field "results.1.ref" is "observation/berth"
    And the result field "results.2.code" is "referenced_required"
    And the result field "results.3.code" is "not_found"
    And "observation/gauge" does not exist
    And "observation/berth" does not exist
    And the entity "observation/crane" field "title" is "Crane 4 idle"
    When the owner runs "git show -s --format=%(trailers:only,unfold) HEAD"
    Then the output contains "A2kay-Entity: kay://entity/observation/gauge"
    And the output contains "A2kay-Entity: kay://entity/observation/berth"

  Scenario: A force beside the items is every delete's default
    Given an assessment "Tide tables are wrong" with:
      """
      {"id": "31", "parent": "project/7", "fields": {"evidence": ["observation/crane"], "source_lost": "fixture"}}
      """
    When the agent calls "delete" with:
      """
      {"force": true, "items": [{"ref": "observation/crane"}, {"ref": "observation/berth"}]}
      """
    Then the result field "results.0.dangling_referrers" is "assessment/31"
    And "observation/crane" does not exist
    And "observation/berth" does not exist

  Scenario Outline: A call-wide fault refuses the whole call, update and delete alike, and writes nothing
    When the agent calls "<verb>" with:
      """
      <arguments>
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "<mentions>"
    And the entity "observation/berth" field "title" is "Berth 2 flooded"

    Examples:
      | verb   | arguments                                                                              | mentions |
      | update | {"items": []}                                                                          | items    |
      | delete | {"items": []}                                                                          | items    |
      | update | {"ref": "observation/gauge", "force": true, "items": [{"ref": "observation/berth"}]}   | ref      |
      | delete | {"ref": "observation/gauge", "items": [{"ref": "observation/berth"}]}                  | ref      |
      | update | {"version": "v1", "items": [{"ref": "observation/berth"}]}                             | version  |

  @bug:a2kay-sdz9
  Scenario: With validate_only an update is checked and answered as a real call would, and nothing is written
    Given the vault's files and commit are noted
    And the agent has read "observation/gauge"
    When the agent calls "update" with:
      """
      {"ref": "observation/gauge", "version": "$version_read", "fields": {"date": "2026-10-01"}, "validate_only": true}
      """
    Then the result field "validate_only" is "true"
    And the result field "ref" is "observation/gauge"
    And the vault's files and commit are as they were noted
    When the agent calls "update" with:
      """
      {"validate_only": true, "items": [{"ref": "observation/berth", "force": true, "fields": {"date": "2026-10-02"}}, {"ref": "observation/crane", "force": true, "fields": {"nature": "guessed"}}]}
      """
    Then the result field "results.0.validate_only" is "true"
    And the result field "results.1.code" is "validation_failed"
    And the vault's files and commit are as they were noted
