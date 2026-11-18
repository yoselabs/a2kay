@agent @spec:entity-crud @spec:vault-history @spec:id-links
Feature: File many entities in one call
  An agent filing a whole meeting or project sends its entities as one batch: what they share is
  said once at the top of the call, beside `items`, an item names another by the `$name` it was given in `ref_as`, and each
  item gets its own ref or its own refusal. The batch lands as one commit.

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

  @bug:a2kay-ba8o.59
  Scenario: Each created item says which links it made, by link field
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "fields": {"date": "2026-10-09", "nature": "measured", "attributed_to": ["person/robin"], "derived_from": ["$survey"]},
        "items": [
          {"type": "source", "title": "Quay survey", "ref_as": "survey", "parent": null},
          {"title": "Robin: gauge 3 reads 40 cm high", "body": "## Observed\nGauge 3 read 40 cm high.\n"}
        ]
      }
      """
    Then the result field "results.0.links" is not set
    And the result field "results.1.links.derived_from" is "source/quay-survey"
    And the result field "results.1.links.attributed_to" is "person/robin"

  @real_git
  Scenario: The agent files a source, what it says and an assessment on it in one call
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "fields": {"date": "2026-10-09", "nature": "measured", "attributed_to": ["person/robin"], "derived_from": ["$survey"]},
        "items": [
          {"type": "source", "title": "Quay survey", "ref_as": "survey", "parent": null},
          {"title": "Robin: gauge 3 reads 40 cm high", "ref_as": "gauge", "body": "## Observed\nGauge 3 read 40 cm high.\n"},
          {"title": "Robin: berth 2 floods at spring tide", "ref_as": "berth", "body": "## Observed\nBerth 2 flooded on the spring tide.\n"},
          {"type": "assessment", "title": "The quay needs raising", "fields": {"evidence": ["$gauge", "$berth"]}, "body": "## Why\nThe gauges read high: [[$gauge]].\n"}
        ]
      }
      """
    Then the result field "results.*.ref" is "source/quay-survey, observation/robin-gauge-3-reads-40-cm-high, observation/robin-berth-2-floods-at-spring-tide, assessment/1"
    And the result field "results.0.ref_as" is "survey"
    And the result field "results.1.ref_as" is "gauge"
    And the result field "results.2.ref_as" is "berth"
    And the entity "observation/robin-gauge-3-reads-40-cm-high" matches:
      """
      {"ancestors": [{"ref": "project/7"}], "fields": {"date": "2026-10-09", "attributed_to": [{"ref": "person/robin"}], "derived_from": [{"ref": "source/quay-survey"}]}}
      """
    And the entity "assessment/1" matches:
      """
      {"ancestors": [{"ref": "project/7"}], "fields": {"evidence": [{"ref": "observation/robin-gauge-3-reads-40-cm-high"}, {"ref": "observation/robin-berth-2-floods-at-spring-tide"}]}}
      """
    And the entity "assessment/1" field "body" contains "[[observation/robin-gauge-3-reads-40-cm-high]]"
    And the entity "source/quay-survey" field "ancestors" has 0 items
    When the owner runs "git show -s --format=%(trailers:only,unfold) HEAD"
    Then the output contains "A2kay-Entity: kay://entity/source/quay-survey"
    And the output contains "A2kay-Entity: kay://entity/assessment/1"

  Scenario: A refused item leaves the others written, and an item that names it is refused too
    Given a source "Quay survey" with:
      """
      {"id": "quay-survey"}
      """
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "fields": {"date": "2026-10-09", "derived_from": ["source/quay-survey"]},
        "items": [
          {"title": "Robin: gauge 3 reads 40 cm high", "body": "## Observed\nGauge 3 read 40 cm high.\n"},
          {"title": "Robin: the berth floods", "ref_as": "berth", "fields": {"derived_from": null}, "body": "## Observed\nBerth 2 flooded.\n"},
          {"type": "assessment", "title": "The quay needs raising", "fields": {"evidence": ["$berth"]}, "body": "## Why\nIt floods.\n"},
          {"title": "Robin: crane 4 is idle", "body": "## Observed\nCrane 4 stood idle all week.\n"}
        ]
      }
      """
    Then the result field "results.0.ref" is "observation/robin-gauge-3-reads-40-cm-high"
    And the result field "results.1.ref_as" is "berth"
    And the result field "results.1.code" is "validation_failed"
    And the result field "results.1.message" contains "derived_from"
    And the result field "results.2.code" is "dependency_failed"
    And the result field "results.2.message" contains "$berth"
    And the result field "results.3.ref" is "observation/robin-crane-4-is-idle"
    And "assessment/1" does not exist

  Scenario: An item may name one listed after it, but not a name no item was given
    When the agent calls "create" with:
      """
      {
        "parent": "project/7",
        "items": [
          {"type": "assessment", "title": "The quay needs raising", "fields": {"source_lost": "fixture", "depends_on": ["$tide"]}, "body": "## Why\nThe tide rises.\n"},
          {"type": "assessment", "fields": {"source_lost": "fixture"}, "title": "Spring tides are rising", "ref_as": "tide", "body": "## Why\nThe gauges say so.\n"},
          {"type": "assessment", "title": "Cranes need moving", "fields": {"source_lost": "fixture", "depends_on": ["$quay"]}, "body": "## Why\nThe quay moves.\n"}
        ]
      }
      """
    Then the result field "results.0.ref" is "assessment/2"
    And the result field "results.1.ref" is "assessment/1"
    And the entity "assessment/2" matches:
      """
      {"fields": {"depends_on": [{"ref": "assessment/1"}]}}
      """
    And the result field "results.2.code" is "invalid_argument"
    And the result field "results.2.message" contains "$quay"
    And the result field "results.2.message" contains "within one call"
    And the result field "results.2.hint" contains "the ref an earlier call returned"

  @bug:a2kay-ba8o.26
  Scenario: Two items whose bodies link each other are refused, with how to link them instead
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "fields": {"date": "2026-10-09", "nature": "measured", "attributed_to": ["person/robin"], "source_lost": "fixture"},
        "items": [
          {"title": "Robin: berth 2 floods", "id": "berth-floods", "body": "## Observed\nBerth 2 flooded; see [[observation/gauge-high]].\n"},
          {"title": "Robin: gauge 3 reads high", "id": "gauge-high", "body": "## Observed\nGauge 3 read 40 cm high; see [[observation/berth-floods]].\n"}
        ]
      }
      """
    Then the result field "results.*.code" is "dependency_failed, dependency_failed"
    And the result field "hint" contains "update"

  @bug:a2kay-ba8o.37
  Scenario: A body link to the explicit id of an item later in the call is written after it, with no ref_as
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "fields": {"date": "2026-10-09", "nature": "measured", "attributed_to": ["person/robin"], "source_lost": "fixture"},
        "items": [
          {"title": "Robin: berth 2 floods", "id": "berth-floods", "body": "## Observed\nBerth 2 flooded; see [[observation/gauge-high|the gauge]].\n"},
          {"title": "Robin: gauge 3 reads high", "id": "gauge-high", "body": "## Observed\nGauge 3 read 40 cm high.\n"}
        ]
      }
      """
    Then the result field "results.0.ref" is "observation/berth-floods"
    And the result field "results.1.ref" is "observation/gauge-high"

  @bug:a2kay-ba8o.37
  Scenario: A parent and a link field naming the explicit id of an item later in the call are written after it
    When the agent calls "create" with:
      """
      {
        "items": [
          {"type": "observation", "title": "Robin: berth 2 floods", "id": "berth-floods", "parent": "project/7",
           "fields": {"date": "2026-10-09", "nature": "measured", "attributed_to": ["person/robin"], "source_lost": "fixture"}, "body": "## Observed\nBerth 2 flooded.\n"},
          {"type": "assessment", "title": "The quay needs raising", "parent": "project/7",
           "fields": {"source_lost": "fixture", "evidence": ["observation/berth-floods"]}, "body": "## Why\nIt floods.\n"}
        ]
      }
      """
    Then the result field "results.0.ref" is "observation/berth-floods"
    And the result field "results.1.ref" is "assessment/1"

  @bug:a2kay-ba8o.37
  Scenario: An item that names a refused item says its own refusal as well
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "fields": {"date": "2026-10-09", "nature": "measured", "attributed_to": ["person/robin"], "source_lost": "fixture"},
        "items": [
          {"title": "Robin: the berth floods", "ref_as": "berth", "fields": {"date": "not a date"}, "body": "## Observed\nBerth 2 flooded.\n"},
          {"type": "assessment", "title": "The quay needs raising", "fields": {"evidence": ["$berth"], "expires": "next tuesday-ish"}, "body": "## Why\nIt floods.\n"}
        ]
      }
      """
    Then the result field "results.0.code" is "validation_failed"
    And the result field "results.1.code" is "dependency_failed"
    And the result field "results.1.message" contains "$berth"
    And the result field "results.1.message" contains "expires"

  Scenario: Items that name each other are refused, with how to link them instead
    When the agent calls "create" with:
      """
      {
        "type": "assessment", "parent": "project/7",
        "items": [
          {"title": "The quay needs raising", "ref_as": "quay", "fields": {"contradicts": ["$keep"]}, "body": "## Why\nIt floods.\n"},
          {"title": "The quay can stay", "ref_as": "keep", "fields": {"contradicts": ["$quay"]}, "body": "## Why\nIt drains.\n"}
        ]
      }
      """
    Then the result field "results.*.code" is "dependency_failed, dependency_failed"
    And the result field "hint" contains "update"
    And "assessment/1" does not exist

  Scenario: A batch sent again after a timeout returns the entities the first one wrote
    Given a source "Quay survey" with:
      """
      {"id": "quay-survey"}
      """
    And the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "fields": {"date": "2026-10-09", "derived_from": ["source/quay-survey"]},
        "items": [
          {"title": "Robin: gauge 3 reads 40 cm high", "ref_as": "gauge", "body": "## Observed\nGauge 3 read 40 cm high.\n"},
          {"type": "assessment", "title": "The quay needs raising", "fields": {"evidence": ["$gauge"]}, "body": "## Why\nIt floods.\n"}
        ]
      }
      """
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "fields": {"date": "2026-10-09", "derived_from": ["source/quay-survey"]},
        "items": [
          {"title": "Robin: gauge 3 reads 40 cm high", "ref_as": "gauge", "body": "## Observed\nGauge 3 read 40 cm high.\n"},
          {"type": "assessment", "title": "The quay needs raising", "fields": {"evidence": ["$gauge"]}, "body": "## Why\nIt floods.\n"}
        ]
      }
      """
    Then the result field "results.*.ref" is "observation/robin-gauge-3-reads-40-cm-high, assessment/1"
    And the result field "results.*.changed" is "false, false"
    And "assessment/2" does not exist

  Scenario: A batch that also names a single entity is refused before anything is written
    When the agent calls "create" with:
      """
      {"type": "assessment", "fields": {"source_lost": "fixture"}, "title": "The quay needs raising", "items": [{"type": "assessment", "title": "Spring tides are rising"}]}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "items"
    And the refusal field "hint" contains "one: type="
    And "assessment/1" does not exist

  @bug:a2kay-wl94.23
  Scenario Outline: What belongs to one entity is refused beside items, whichever it is
    When the agent calls "create" with:
      """
      {"type": "observation", "parent": "project/7", <own>, "items": [{"title": "Robin: gauge 3 reads 40 cm high"}]}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "items"
    And "observation/robin-gauge-3-reads-40-cm-high" does not exist

    Examples:
      | own                                    |
      | "title": "One more"                    |
      | "id": "one-more"                       |
      | "body": "One more."                    |
      | "transcript": "[09:00:12] owner: hi"   |

  Scenario: Each item carries its own attached file, and the call's top-level attach is the one an item without its own takes
    Given a local file "survey-a.txt" containing:
      """
      Berth 4 needs new fenders.
      """
    And a local file "survey-b.txt" containing:
      """
      Berth 7 needs a new ladder.
      """
    And a local file "cover.txt" containing:
      """
      Both surveys were taken in October.
      """
    When the agent calls "create" with:
      """
      {
        "type": "source", "attach": "cover.txt",
        "items": [
          {"title": "Berth 4 survey", "id": "berth-4", "attach": {"local_file": "survey-a.txt", "role": "transcript"}},
          {"title": "Berth 7 survey", "id": "berth-7", "attach": "survey-b.txt"},
          {"title": "Pier survey", "id": "pier"},
          {"title": "Loose note", "id": "loose", "attach": null}
        ]
      }
      """
    Then the result field "results.*.ref" is "source/berth-4, source/berth-7, source/pier, source/loose"
    And "source/berth-4" has attachment "survey-a.txt" of type "text/plain"
    And "source/berth-4" has 1 attachment
    And "source/berth-7" has attachment "survey-b.txt" of type "text/plain"
    And "source/pier" has attachment "cover.txt" of type "text/plain"
    And "source/loose" has 0 attachments

  Scenario: An item whose file the agent may not attach is refused alone, and nothing of it is written
    Given a local file "survey-a.txt" containing:
      """
      Berth 4 needs new fenders.
      """
    And a local file "host-keys.txt" outside the attach folders containing:
      """
      Host *
      """
    When the agent calls "create" with:
      """
      {
        "type": "source",
        "items": [
          {"title": "Berth 4 survey", "id": "berth-4", "attach": "survey-a.txt"},
          {"title": "Host notes", "id": "host-notes", "attach": "host-keys.txt"}
        ]
      }
      """
    Then the result field "results.0.ref" is "source/berth-4"
    And the result field "results.1.code" is "invalid_argument"
    And the result field "results.1.message" contains "attachment_path_not_allowed"
    And "source/berth-4" has 1 attachment
    And "source/host-notes" does not exist

  @bug:a2kay-rded
  Scenario: A warning every item earned is said once, at the top of the call
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "fields": {"date": "2026-10-09", "source_lost": "fixture"},
        "items": [
          {"title": "Robin: gauge 3 reads 40 cm high", "body": "## Observed\nGauge 3 read 40 cm high.\n"},
          {"title": "Robin: berth 2 floods at spring tide", "body": "## Observed\nBerth 2 flooded.\n"},
          {"title": "Robin: crane 4 is idle", "body": "## Observed\nCrane 4 stood idle.\n"}
        ]
      }
      """
    Then the result field "warnings" contains "novelty_unchecked"
    And the result field "warnings" has 1 item
    And the result field "results.0.warnings" is not set
    And the result field "results.1.warnings" is not set
    And the result field "results.2.warnings" is not set

  @bug:a2kay-ba8o.49
  Scenario: A title is accepted beside the fields or inside them, in create and in an item, and two that differ are refused
    When the agent calls "create" with:
      """
      {"type": "note", "fields": {"title": "Quay lamp notes"}, "body": "The lamp flickers.\n"}
      """
    Then the result field "ref" is "note/quay-lamp-notes"
    When the agent calls "create" with:
      """
      {"type": "note", "title": "Quay lamp notes again", "fields": {"title": "Quay lamp notes again"}, "body": "The lamp flickers.\n"}
      """
    Then the result field "ref" is "note/quay-lamp-notes-again"
    When the agent calls "create" with:
      """
      {"type": "note", "title": "One title", "fields": {"title": "Another title"}, "body": "The lamp flickers.\n"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "given twice and differs"
    When the agent calls "create" with:
      """
      {"type": "note", "items": [{"fields": {"title": "Pier lamp notes"}, "body": "Dim.\n"}, {"title": "A", "fields": {"title": "B"}, "body": "Dim.\n"}]}
      """
    Then the result field "results.0.ref" is "note/pier-lamp-notes"
    And the result field "results.1.message" contains "given twice and differs"

  @bug:a2kay-sdz9
  Scenario: With validate_only the batch is checked and answered as a real call would, and nothing is written
    Given the vault's files and commit are noted
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "validate_only": true,
        "items": [
          {"type": "source", "title": "Quay survey", "id": "quay-survey", "ref_as": "survey", "parent": null},
          {"title": "Gauge 3 reads high", "ref_as": "gauge", "fields": {"date": "2026-10-09", "nature": "measured", "derived_from": ["$survey"]}, "body": "## Observed\nGauge 3 read high.\n"},
          {"title": "Berth 2 floods", "fields": {"date": "2026-10-09", "nature": "guessed", "derived_from": ["$survey"]}}
        ]
      }
      """
    Then the result field "results.0.ref" is "source/quay-survey"
    And the result field "results.0.validate_only" is "true"
    And the result field "results.1.validate_only" is "true"
    And the result field "results.2.code" is "validation_failed"
    And the vault's files and commit are as they were noted
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7",
        "items": [
          {"type": "source", "title": "Quay survey", "id": "quay-survey", "ref_as": "survey", "parent": null},
          {"title": "Gauge 3 reads high", "ref_as": "gauge", "fields": {"date": "2026-10-09", "nature": "measured", "derived_from": ["$survey"]}, "body": "## Observed\nGauge 3 read high.\n"},
          {"title": "Berth 2 floods", "fields": {"date": "2026-10-09", "nature": "guessed", "derived_from": ["$survey"]}}
        ]
      }
      """
    Then the result field "results.2.code" is "validation_failed"
    And the result field "results.0.ref" is "source/quay-survey"
    And the result field "results.1.validate_only" is not set

  @bug:a2kay-es7d.5
  Scenario Outline: An id outside letters, digits, dot, underscore and hyphen is refused wherever an id is given
    # A web link (`<base>/e/<kind>/<id>`) is built from the ref with no escaping, so no verb may admit an id that needs one.
    When the agent calls "create" with:
      """
      {"type": "person", "title": "Max Rowe", "id": "<id>"}
      """
    Then the call is refused with "invalid_argument"
    When the agent calls "create" with:
      """
      {"type": "person", "items": [{"title": "Max Rowe", "id": "<id>"}]}
      """
    Then the result field "results.0.ref" is not set
    And the result field "results.0.code" is "invalid_argument"
    And "person/<id>" does not exist

    Examples:
      | id         |
      | max rowe   |
      | max#rowe   |
      | max/rowe   |
      | max(1)     |
      | Zoë        |
