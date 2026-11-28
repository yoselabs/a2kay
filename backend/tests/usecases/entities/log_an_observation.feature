@agent @spec:observation-kind @spec:entity-crud @spec:validation-service
Feature: Log an observation
  An agent logs what someone said, did or measured on a date, citing the record it came from,
  so an assessment can later rest on it. The server files it under the month it happened, points
  at the near matches it already holds, and never merges or refuses on similarity.

  Background:
    Given a fresh vault served over MCP, with sensitivity on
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
    And the refusal field "message" contains "cite the record it came from in derived_from"
    And the refusal field "message" contains "say in source_lost why none exists"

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
    And the refusal field "message" contains "one of derived_from or source_lost, not both"

  @bug:a2kay-ba8o.23
  Scenario: A statement made to the agent in a live chat is cited through the session filed once as a chat conversation
    Given a local file "2026-11-07_09-00-00Z.chat.md" containing:
      """
      [2026-11-07 09:00] owner: The berth survey is final, nobody edits it after Friday.
      [2026-11-07 09:01] agent: Noted.
      """
    And a conversation "Chat with the agent about the berth survey" with:
      """
      {"id": "2026-11-07_09-00-00Z", "fields": {"medium": "chat", "channel": "Claude Code", "thread": "session-harbor", "started_at": "2026-11-07T09:00:00Z", "ended_at": "2026-11-07T09:01:00Z", "records": [{"file": "2026-11-07_09-00-00Z.chat.md", "kind": "chat", "produced_by": "agent:claude-code"}], "minutes": "pending"}, "attach": {"local_file": "2026-11-07_09-00-00Z.chat.md", "role": "transcript"}}
      """
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: the berth survey is final and frozen after Friday", "parent": "project/7", "fields": {"date": "2026-11-07", "nature": "said", "attributed_to": ["person/robin"], "derived_from": ["conversation/2026-11-07_09-00-00Z"], "excerpts": [{"record": "conversation/2026-11-07_09-00-00Z", "at": "#1", "quote": "The berth survey is final"}]}, "body": "## Observed\nThe survey is final.\n"}
      """
    Then the result field "ref" contains "observation/robin-the-berth-survey-is-final"
    And the entity "conversation/2026-11-07_09-00-00Z" matches:
      """
      {"fields": {"medium": "chat", "records": [{"file": "2026-11-07_09-00-00Z.chat.md", "kind": "chat", "produced_by": "agent:claude-code"}]}}
      """

  @bug:a2kay-ba8o.30
  Scenario Outline: A tool run is a low-trust source, cited by an observation whose author is an org or nobody
    Given an org "Acme Registry" with:
      """
      {"id": "acme-registry"}
      """
    When the agent calls "create" with:
      """
      {"type": "source", "title": "Certificate log query: harbor.example", "fields": {"trust": "low", "origin": "tool run: ct-search, session harbor", "note": "query: harbor.example"}}
      """
    Then the entity "source/certificate-log-query-harbor-example" matches:
      """
      {"fields": {"trust": "low", "origin": "tool run: ct-search, session harbor"}}
      """
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "The registry lists three certificates for harbor.example", "parent": "project/7", "fields": {"date": "2026-11-07", "nature": "observed", <author>"derived_from": ["source/certificate-log-query-harbor-example"]}, "body": "## Observed\nThree certificates.\n"}
      """
    Then the result field "ref" contains "observation/the-registry-lists-three"

    Examples:
      | author                              |
      | "attributed_to": ["org/acme-registry"], |
      |                                     |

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
    And the result field "warnings" contains "task, one point, new, bears"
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

  @bug:a2kay-wl94.3
  Scenario: Another speaker's same point is a count and the nearest one, not a list of full candidates
    Given an observation "Robin: gauge 3 reads 40 cm high" with:
      """
      {"id": "gauge-high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]}}
      """
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Sam: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-12", "attributed_to": ["person/sam"], "derived_from": ["source/berth-survey"]}, "body": "## Observed\nSam saw it.\n"}
      """
    Then the result field "candidates" is not set
    And the result field "near_matches" is "1"
    And the result field "nearest.ref" is "observation/gauge-high"
    And the result field "nearest.score" is "0.75"

  @bug:a2kay-wl94.3
  Scenario: candidates=false leaves the near matches out
    Given an observation "Robin: gauge 3 reads 40 cm high" with:
      """
      {"id": "gauge-high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]}}
      """
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 still reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-20", "attributed_to": ["person/robin"], "derived_from": ["source/berth-survey"]}, "body": "## Observed\nStill high.\n", "candidates": false}
      """
    Then the result field "candidates" is not set
    And the result field "nearest" is not set
    And the result field "near_matches" is not set
    And the result field "warnings" contains "near_duplicate: observation/gauge-high"

  @bug:a2kay-wl94.3
  Scenario: A batch of twenty observations about different points stays small
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]},
        "items": [
          {"title": "Robin: crane stalled at dawn", "body": "## Observed\ncrane stalled at dawn.\n"},
          {"title": "Robin: pump three failed", "body": "## Observed\npump three failed.\n"},
          {"title": "Robin: fog closed the channel", "body": "## Observed\nfog closed the channel.\n"},
          {"title": "Robin: ferry skipped noon sailing", "body": "## Observed\nferry skipped noon sailing.\n"},
          {"title": "Robin: dredger hit bedrock", "body": "## Observed\ndredger hit bedrock.\n"},
          {"title": "Robin: lamp flickered nightly", "body": "## Observed\nlamp flickered nightly.\n"},
          {"title": "Robin: buoy drifted north", "body": "## Observed\nbuoy drifted north.\n"},
          {"title": "Robin: tug needed repairs", "body": "## Observed\ntug needed repairs.\n"},
          {"title": "Robin: warehouse roof leaked", "body": "## Observed\nwarehouse roof leaked.\n"},
          {"title": "Robin: gate hinge snapped", "body": "## Observed\ngate hinge snapped.\n"},
          {"title": "Robin: ramp surface cracked", "body": "## Observed\nramp surface cracked.\n"},
          {"title": "Robin: tide table misprinted", "body": "## Observed\ntide table misprinted.\n"},
          {"title": "Robin: signal mast swayed", "body": "## Observed\nsignal mast swayed.\n"},
          {"title": "Robin: fuel barge delayed", "body": "## Observed\nfuel barge delayed.\n"},
          {"title": "Robin: pilot boat idled", "body": "## Observed\npilot boat idled.\n"},
          {"title": "Robin: cable reel missing", "body": "## Observed\ncable reel missing.\n"},
          {"title": "Robin: bollard rusted through", "body": "## Observed\nbollard rusted through.\n"},
          {"title": "Robin: scaffold tilted east", "body": "## Observed\nscaffold tilted east.\n"},
          {"title": "Robin: generator coughed twice", "body": "## Observed\ngenerator coughed twice.\n"},
          {"title": "Robin: survey stake vanished", "body": "## Observed\nsurvey stake vanished.\n"}
        ]
      }
      """
    Then the result field "results.*.ref" has 20 items
    And the result is under 7500 bytes

  @bug:a2kay-ba8o.15
  Scenario: Siblings of one call are not near matches of each other, and a shared date prefix is no likeness
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "fields": {"date": "2026-10-14", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]},
        "items": [
          {"title": "2026-10-14: pump three failed", "body": "## Observed\npump three failed.\n"},
          {"title": "2026-10-14: pump four failed", "body": "## Observed\npump four failed.\n"},
          {"title": "2026-10-14: pump five failed", "body": "## Observed\npump five failed.\n"}
        ]
      }
      """
    Then the result field "results.*.ref" has 3 items
    And the result field "results.1.candidates" is not set
    And the result field "results.1.nearest" is not set
    And the result field "results.1.near_matches" is not set
    And the result field "results.2.candidates" is not set
    And the result field "results.2.nearest" is not set
    And the result field "results.2.near_matches" is not set
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "2026-10-21: lamp flickered nightly", "parent": "project/7", "fields": {"date": "2026-10-21", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]}, "body": "## Observed\nlamp flickered.\n"}
      """
    Then the result field "nearest" is not set
    And the result field "near_matches" is not set

  @bug:a2kay-wl94.7
  Scenario: A speaker is swapped by replacing the set, which intro marks and the refusal points to
    Given an observation "Robin: gauge 3 reads 40 cm high" with:
      """
      {"id": "gauge-high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]}}
      """
    When the agent calls "intro" with:
      """
      {"kinds": ["observation"], "purpose": "write"}
      """
    Then the result matches:
      """
      {"kinds": [{"fields": [{"name": "attributed_to", "set": true}]}]}
      """
    When the agent calls "update" with:
      """
      {"ref": "observation/gauge-high", "fields": {"attributed_to": ["person/sam"]}}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "hint" contains "replace"
    When the agent calls "update" with:
      """
      {"ref": "observation/gauge-high", "fields": {"attributed_to": ["person/sam"]}, "replace": ["attributed_to"]}
      """
    Then the entity "observation/gauge-high" matches:
      """
      {"fields": {"attributed_to": [{"ref": "person/sam"}]}}
      """
    And the result field "members.attributed_to" is "person/sam"
    When the agent calls "update" with:
      """
      {"ref": "observation/gauge-high", "fields": {"title": "Sam: gauge 3 reads 40 cm high"}, "replace": ["attributed_to"]}
      """
    Then the call is refused with "invalid_argument"
    When the agent calls "update" with:
      """
      {"ref": "observation/gauge-high", "fields": {"date": "2026-10-10"}, "replace": ["date"]}
      """
    Then the call is refused with "invalid_argument"

  @bug:a2kay-ba8o.1
  Scenario: A refused excerpt says what was received, so a record spelled as the transcript file is not a dead end
    Given a local file "gauge-call.transcript.md" containing:
      """
      [00:04] S2: Gauge 3 reads forty centimetres high.
      """
    And a conversation "Gauge call" with:
      """
      {"id": "2026-10-09_09-00-00Z", "fields": {"started_at": "2026-10-09T09:00:00Z"}, "body": "## Summary\nGauge 3 is high.\n", "attach": {"local_file": "gauge-call.transcript.md", "role": "transcript"}}
      """
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["conversation/2026-10-09_09-00-00Z"], "excerpts": [{"record": "gauge-call.transcript.md", "at": "0:04", "quote": "Gauge 3 reads forty centimetres high."}]}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "excerpts given, for gauge-call.transcript.md"
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["conversation/2026-10-09_09-00-00Z"]}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "no excerpts given"

  @bug:a2kay-6x01.28
  Scenario: An observation title that leans on its context is refused with what to name, and a title that reads alone is written
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: they moved the dredging to next week", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]}, "body": "## Observed\nThe dredging moved.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "unresolved_deictic", "field": "title", "words": ["next week", "they"]}]}}
      """
    And the refusal field "message" contains "name who and what"
    And the refusal field "message" contains "task, one point, new, bears"
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: the port authority moved the dredging to 2026-10-19", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]}, "body": "## Observed\nThe dredging moved.\n"}
      """
    Then the result field "ref" is "observation/robin-the-port-authority-moved-the-dredging-to"
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: \"they are gone\" about the berth cranes", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]}, "body": "## Observed\nThe cranes are gone.\n"}
      """
    Then the result field "ref" contains "robin-they-are-gone"

  @bug:a2kay-6x01.28
  Scenario: A batch refuses only the observation whose title leans on its context, and a rename to one is refused in update and in a batch of updates
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "fields": {"date": "2026-10-09", "derived_from": ["source/tide-report"]},
        "items": [
          {"title": "Robin: the gauge is high today", "fields": {"attributed_to": ["person/robin"]}, "body": "## Observed\nHigh.\n"},
          {"title": "Robin: gauge 3 reads 40 cm high", "fields": {"attributed_to": ["person/robin"]}, "body": "## Observed\nHigh.\n"},
          {"title": "Sam: gauge 4 reads 20 cm low", "fields": {"attributed_to": ["person/sam"]}, "body": "## Observed\nLow.\n"}
        ]
      }
      """
    Then the result field "results.0.code" is "validation_failed"
    And the result field "results.1.ref" is "observation/robin-gauge-3-reads-40-cm-high"
    And the result field "results.2.ref" is "observation/sam-gauge-4-reads-20-cm-low"
    When the agent calls "update" with:
      """
      {"ref": "observation/robin-gauge-3-reads-40-cm-high", "title": "Robin: here the gauge reads 40 cm"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "unresolved_deictic", "field": "title"}]}}
      """
    When the agent calls "update" with:
      """
      {"items": [
        {"ref": "observation/robin-gauge-3-reads-40-cm-high", "title": "Robin: the gauge reads 40 cm tomorrow"},
        {"ref": "observation/sam-gauge-4-reads-20-cm-low", "title": "Sam: gauge 4 reads 22 cm low"}
      ]}
      """
    Then the result field "results.0.code" is "validation_failed"
    And the result field "results.1.ref" is "observation/sam-gauge-4-reads-20-cm-low"

  @bug:a2kay-6x01.28
  Scenario: A decision or an assessment whose title leans on its context is written: only an observation's title is refused
    When the agent calls "create" with:
      """
      {"type": "assessment", "title": "They said the dredging is late", "parent": "project/7", "fields": {"derived_from": ["source/tide-report"]}, "body": "Notes.\n"}
      """
    Then the result field "ref" is "assessment/1"
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Move it to next week", "parent": "project/7", "fields": {"decided_by": "person/robin", "derived_from": ["source/tide-report"]}, "body": "Notes.\n"}
      """
    Then the result field "ref" is "decision/1"

  @bug:a2kay-6x01.28
  Scenario: A body holding backslash-quotes is stored with plain quotes outside code, on create and on update, and a resend changes nothing
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: the gate is shut", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["source/tide-report"]}, "body": "## Observed\nRobin said \\\"shut\\\".\n"}
      """
    Then the result field "warnings" does not contain "escaped_quote"
    And the entity "observation/robin-the-gate-is-shut" field "body" does not contain "said \"
    And the entity "observation/robin-the-gate-is-shut" field "body" does not contain "shut\"
    When the agent calls "update" with:
      """
      {"ref": "observation/robin-the-gate-is-shut", "body": "## Observed\nRobin said \\\"shut\\\" again.\n"}
      """
    Then the result field "changed" is "true"
    And the entity "observation/robin-the-gate-is-shut" field "body" does not contain "said \"
    When the agent calls "update" with:
      """
      {"ref": "observation/robin-the-gate-is-shut", "body": "## Observed\nRobin said \\\"shut\\\" again.\n"}
      """
    Then the result field "changed" is "false"

  @bug:a2kay-6x01.28
  Scenario: Backslash-quotes inside inline code or a code fence are the author's and stay
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Quoting notes", "parent": "project/7", "body": "Use `\\\"x\\\"` in a string.\n\n```\nsay(\\\"hi\\\")\n```\n\nRobin said \\\"go\\\".\n"}
      """
    Then the entity "doc/quoting-notes" field "body" contains "`\"
    And the entity "doc/quoting-notes" field "body" contains "say(\"
    And the entity "doc/quoting-notes" field "body" does not contain "said \"

  @bug:a2kay-6x01.28
  Scenario: A retried create whose body holds backslash-quotes is deduplicated, not refused, in create, in a batch and with a body file
    Given a local file "quote.md" containing:
      """
      Robin said \"shut\" from a file.
      """
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Retry one", "id": "q1", "parent": "project/7", "body": "Robin said \\\"shut\\\" today.\n"}
      """
    And the agent calls "create" with:
      """
      {"type": "doc", "title": "Retry one", "id": "q1", "parent": "project/7", "body": "Robin said \\\"shut\\\" today.\n"}
      """
    Then the result field "ref" is "doc/q1"
    And the result field "changed" is "false"
    When the agent calls "create" with:
      """
      {"type": "doc", "parent": "project/7", "items": [{"title": "Retry two", "id": "q2", "body": "Robin said \\\"shut\\\" today.\n"}]}
      """
    And the agent calls "create" with:
      """
      {"type": "doc", "parent": "project/7", "items": [{"title": "Retry two", "id": "q2", "body": "Robin said \\\"shut\\\" today.\n"}]}
      """
    Then the result field "results.0.ref" is "doc/q2"
    And the result field "results.0.changed" is "false"
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Retry three", "id": "q3", "parent": "project/7", "body_file": "quote.md"}
      """
    And the agent calls "create" with:
      """
      {"type": "doc", "title": "Retry three", "id": "q3", "parent": "project/7", "body_file": "quote.md"}
      """
    Then the result field "ref" is "doc/q3"
    And the result field "changed" is "false"
    And the result field "body_sha256" is "c7aacf3b70bf5fbc9fb936b889f47b244c7d0627ec46278a5b90739009170753"
    And the result field "body_sha256" is not "2a7799a5870d0c1662796f8b8f2f0f2880bee3934e9e188511ba904dd1b3b473"

  @bug:a2kay-6x01.28
  Scenario: Every other way to write a body stores plain quotes too: edits, a batch of creates, a batch of updates, a body file
    Given a local file "quote.md" containing:
      """
      Robin said \"shut\" from a file.
      """
    And a doc "Notes one" with id "one" and body:
      """
      Plain text.
      """
    And a doc "Notes two" with id "two" and body:
      """
      Plain text.
      """
    When the agent calls "update" with:
      """
      {"ref": "doc/one", "edits": [{"old_string": "Plain text.", "new_string": "Robin said \\\"edit\\\"."}]}
      """
    Then the entity "doc/one" field "body" does not contain "said \"
    When the agent calls "update" with:
      """
      {"items": [{"ref": "doc/two", "body": "Robin said \\\"batch\\\"."}]}
      """
    Then the entity "doc/two" field "body" does not contain "said \"
    When the agent calls "create" with:
      """
      {"type": "doc", "parent": "project/7", "items": [{"title": "Notes three", "id": "three", "body": "Robin said \\\"items\\\".\n"}]}
      """
    Then the result field "results.0.ref" is "doc/three"
    And the entity "doc/three" field "body" does not contain "said \"
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Notes four", "id": "four", "parent": "project/7", "body_file": "quote.md"}
      """
    Then the entity "doc/four" field "body" does not contain "said \"
    When the agent calls "update" with:
      """
      {"ref": "doc/two", "body_file": "quote.md"}
      """
    Then the entity "doc/two" field "body" does not contain "said \"

  @bug:a2kay-df9l
  Scenario: intro says an observation's date is when it happened, and a year alone is written
    When the agent calls "intro" with:
      """
      {"kinds": ["observation"], "purpose": "write"}
      """
    Then the result field "kinds.0.guidance" contains "when it happened"
    And the result field "kinds.0.guidance" contains "not when it was reported"
    And the result is under 5400 bytes
    When the agent calls "create" with:
      """
      {"type": "observation", "id": "year-only", "title": "Robin: the launch slipped in 2025", "fields": {"date": "2025", "derived_from": ["source/tide-report"]}, "body": "Observed\n"}
      """
    Then the entity "observation/year-only" field "fields.date" starts with "2025"
    And the vault holds "Observations/2025/01/year-only.md"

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


  Scenario: An excerpt points at the passage of the transcript the observation came from, and is written
    Given a local file "gauge-call.transcript.md" containing:
      """
      [00:00] S1: Good morning.
      [00:04] S2: Gauge 3 reads forty
      centimetres high.
      """
    And a conversation "Gauge call" with:
      """
      {"id": "2026-10-09_09-00-00Z", "fields": {"started_at": "2026-10-09T09:00:00Z"}, "body": "## Summary\nGauge 3 is high.\n", "attach": {"local_file": "gauge-call.transcript.md", "role": "transcript"}}
      """
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["conversation/2026-10-09_09-00-00Z"], "excerpts": [{"record": "conversation/2026-10-09_09-00-00Z", "at": "0:04", "quote": "GAUGE 3 reads   forty centimetres high"}]}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the result field "ref" is "observation/robin-gauge-3-reads-40-cm-high"
    And the result field "warnings" does not contain "excerpt_missing"
    And the result field "warnings" does not contain "quote_not_found"
    And the entity "observation/robin-gauge-3-reads-40-cm-high" matches:
      """
      {"fields": {"excerpts": [{"record": {"ref": "conversation/2026-10-09_09-00-00Z"}, "at": "0:04"}]}}
      """

  @bug:a2kay-6x01.28
  Scenario: An observation citing a conversation that holds a transcript is refused without an excerpt, and goes through with one or with a reason from the closed set
    Given a local file "gauge-call.transcript.md" containing:
      """
      [00:04] S2: Gauge 3 reads forty centimetres high.
      """
    And a conversation "Gauge call" with:
      """
      {"id": "2026-10-09_09-00-00Z", "fields": {"started_at": "2026-10-09T09:00:00Z"}, "body": "## Summary\nGauge 3 is high.\n", "attach": {"local_file": "gauge-call.transcript.md", "role": "transcript"}}
      """
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["conversation/2026-10-09_09-00-00Z", "source/tide-report"]}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "excerpt_missing", "field": "excerpts", "record": "conversation/2026-10-09_09-00-00Z"}]}}
      """
    And the refusal field "message" contains "no_excerpt"
    And the refusal field "message" contains "not_quotable, paraphrased, source_unavailable"
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["conversation/2026-10-09_09-00-00Z"], "no_excerpt": "because the minutes say so"}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "not_quotable"
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["conversation/2026-10-09_09-00-00Z"], "no_excerpt": "paraphrased"}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the result field "ref" is "observation/robin-gauge-3-reads-40-cm-high"
    And the result field "warnings" does not contain "excerpt_missing"
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Sam: the tide table is out", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/sam"], "derived_from": ["source/tide-report"]}, "body": "## Observed\nThe tide table is out.\n"}
      """
    Then the result field "ref" is "observation/sam-the-tide-table-is-out"
    And the result field "warnings" does not contain "excerpt_missing"

  @bug:a2kay-6x01.28
  Scenario Outline: A decision, question, assessment or option citing a conversation with a transcript is refused without an excerpt, and the reason lets it through
    Given a local file "gauge-call.transcript.md" containing:
      """
      [00:04] S2: Gauge 3 reads forty centimetres high.
      """
    And a conversation "Gauge call" with:
      """
      {"id": "2026-10-09_09-00-00Z", "fields": {"started_at": "2026-10-09T09:00:00Z"}, "body": "## Summary\nGauge 3 is high.\n", "attach": {"local_file": "gauge-call.transcript.md", "role": "transcript"}}
      """
    When the agent calls "create" with:
      """
      {"type": "<kind>", "title": "Watch the gauge", "parent": "project/7", "fields": {<own>, "derived_from": ["conversation/2026-10-09_09-00-00Z"]}, "body": "Notes on the gauge.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "excerpt_missing", "record": "conversation/2026-10-09_09-00-00Z"}]}}
      """
    When the agent calls "create" with:
      """
      {"type": "<kind>", "title": "Watch the gauge", "parent": "project/7", "fields": {<own>, "derived_from": ["conversation/2026-10-09_09-00-00Z"], "no_excerpt": "not_quotable"}, "body": "Notes on the gauge.\n"}
      """
    Then the result field "ref" is "<kind>/1"

    Examples:
      | kind       | own                                |
      | decision   | "decided_by": "person/robin"       |
      | question   | "kind": "request"                  |
      | assessment | "status": "open"                     |
      | option     | "status": "proposed"               |

  @bug:a2kay-ba8o.1
  Scenario Outline: intro names the excerpt fields of every kind that enforces them, with the shape of an excerpt and the reasons
    When the agent calls "intro" with:
      """
      {"kinds": ["<kind>"], "purpose": "write"}
      """
    Then the result matches:
      """
      {"kinds": [{"fields": [{"name": "excerpts", "fields": [{"name": "record"}, {"name": "at"}, {"name": "quote"}, {"name": "lang"}, {"name": "translation"}]}, {"name": "no_excerpt", "enum": ["not_quotable", "paraphrased", "source_unavailable"]}]}]}
      """

    Examples:
      | kind        |
      | observation |
      | decision    |
      | question    |
      | assessment  |
      | option      |

  @bug:a2kay-ba8o.49
  Scenario: A kind that does not take no_excerpt is refused with the kinds that do
    When the agent calls "create" with:
      """
      {"type": "conversation", "title": "Gauge call", "fields": {"started_at": "2026-10-09T09:00:00Z", "no_excerpt": "paraphrased"}, "body": "## Summary\nGauge 3 is high.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "kinds that take no_excerpt: assessment, decision, observation, option, question"

  @bug:a2kay-6x01.28 @bug:a2kay-ba8o.72
  Scenario: A citation an update adds is refused without an excerpt, in update and in a batch of updates, dry run or not, and an old gap is not the update's to answer for
    Given a local file "gauge-call.transcript.md" containing:
      """
      [00:04] S2: Gauge 3 reads forty centimetres high.
      """
    And a conversation "Gauge call" with:
      """
      {"id": "2026-10-09_09-00-00Z", "fields": {"started_at": "2026-10-09T09:00:00Z"}, "body": "## Summary\nGauge 3 is high.\n"}
      """
    And an observation "Robin: gauge 3 reads 40 cm high" with:
      """
      {"parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["conversation/2026-10-09_09-00-00Z"]}}
      """
    And an observation "Sam: gauge 4 reads 20 cm low" with:
      """
      {"parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/sam"], "derived_from": ["source/tide-report"]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "conversation/2026-10-09_09-00-00Z", "attach": {"local_file": "gauge-call.transcript.md", "role": "transcript"}}
      """
    And the agent calls "update" with:
      """
      {"ref": "observation/robin-gauge-3-reads-40-cm-high", "fields": {"nature": "measured"}}
      """
    Then the result field "changed" is "true"
    When the agent calls "update" with:
      """
      {"ref": "observation/sam-gauge-4-reads-20-cm-low", "add": {"derived_from": ["conversation/2026-10-09_09-00-00Z"]}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "excerpt_missing", "record": "conversation/2026-10-09_09-00-00Z"}]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "observation/sam-gauge-4-reads-20-cm-low", "add": {"derived_from": ["conversation/2026-10-09_09-00-00Z"]}, "validate_only": true}
      """
    Then the call is refused with "validation_failed"
    When the agent calls "update" with:
      """
      {"items": [
        {"ref": "observation/sam-gauge-4-reads-20-cm-low", "add": {"derived_from": ["conversation/2026-10-09_09-00-00Z"]}},
        {"ref": "observation/robin-gauge-3-reads-40-cm-high", "fields": {"nature": "said"}}
      ]}
      """
    Then the result field "results.0.code" is "validation_failed"
    And the result field "results.1.ref" is "observation/robin-gauge-3-reads-40-cm-high"
    When the agent calls "update" with:
      """
      {"items": [{"ref": "observation/sam-gauge-4-reads-20-cm-low", "add": {"derived_from": ["conversation/2026-10-09_09-00-00Z"]}}], "validate_only": true}
      """
    Then the result field "results.0.code" is "validation_failed"
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Sam: gauge 5 reads 10 cm low", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/sam"], "derived_from": ["conversation/2026-10-09_09-00-00Z"]}, "validate_only": true}
      """
    Then the call is refused with "validation_failed"
    When the agent calls "update" with:
      """
      {"ref": "observation/sam-gauge-4-reads-20-cm-low", "add": {"derived_from": ["conversation/2026-10-09_09-00-00Z"]}, "fields": {"no_excerpt": "paraphrased"}}
      """
    Then the result field "changed" is "true"

  @bug:a2kay-6x01.28
  Scenario: A batch of observations refuses only the one citing a conversation with a transcript and no excerpt
    Given a local file "gauge-call.transcript.md" containing:
      """
      [00:04] S2: Gauge 3 reads forty centimetres high.
      """
    And a conversation "Gauge call" with:
      """
      {"id": "2026-10-09_09-00-00Z", "fields": {"started_at": "2026-10-09T09:00:00Z"}, "body": "## Summary\nGauge 3 is high.\n", "attach": {"local_file": "gauge-call.transcript.md", "role": "transcript"}}
      """
    When the agent calls "create" with:
      """
      {
        "type": "observation", "parent": "project/7", "fields": {"date": "2026-10-09"},
        "items": [
          {"title": "Robin: gauge 3 reads 40 cm high", "fields": {"attributed_to": ["person/robin"], "derived_from": ["conversation/2026-10-09_09-00-00Z"]}, "body": "## Observed\nHigh.\n"},
          {"title": "Sam: gauge 4 reads 20 cm low", "fields": {"attributed_to": ["person/sam"], "derived_from": ["conversation/2026-10-09_09-00-00Z"], "excerpts": [{"record": "conversation/2026-10-09_09-00-00Z", "at": "0:04"}]}, "body": "## Observed\nLow.\n"},
          {"title": "Sam: the tide table is out", "fields": {"attributed_to": ["person/sam"], "derived_from": ["source/tide-report"]}, "body": "## Observed\nOut.\n"}
        ]
      }
      """
    Then the result field "results.0.code" is "validation_failed"
    And the result field "results.1.ref" is "observation/sam-gauge-4-reads-20-cm-low"
    And the result field "results.2.ref" is "observation/sam-the-tide-table-is-out"

  Scenario: A quote keeps its own language and carries an English translation, and the quote is checked against the original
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
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["conversation/2026-10-09_09-00-00Z"], "excerpts": [{"record": "conversation/2026-10-09_09-00-00Z", "at": "0:04", "quote": "Pegel drei zeigt vierzig Zentimeter zu hoch.", "lang": "de", "translation": "Gauge three reads forty centimetres too high."}]}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the result field "ref" is "observation/robin-gauge-3-reads-40-cm-high"
    And the result field "warnings" does not contain "quote_not_found"
    And the entity "observation/robin-gauge-3-reads-40-cm-high" matches:
      """
      {"fields": {"excerpts": [{"quote": "Pegel drei zeigt vierzig Zentimeter zu hoch.", "lang": "de", "translation": "Gauge three reads forty centimetres too high."}]}}
      """
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Sam: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/sam"], "derived_from": ["conversation/2026-10-09_09-00-00Z"], "excerpts": [{"record": "conversation/2026-10-09_09-00-00Z", "at": "0:04", "quote": "Gauge three reads forty centimetres too high.", "lang": "de"}]}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the result field "warnings" contains "quote_not_found: conversation/2026-10-09_09-00-00Z"

  Scenario: Translated is no reason a quote cannot be given, so no_excerpt no longer takes it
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
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["conversation/2026-10-09_09-00-00Z"], "no_excerpt": "translated"}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "not_quotable, paraphrased, source_unavailable"

  Scenario: A quote the transcript does not hold is advised against and the write lands
    Given a local file "gauge-call.transcript.md" containing:
      """
      [00:04] S2: Gauge 3 reads forty centimetres high.
      """
    And a conversation "Gauge call" with:
      """
      {"id": "2026-10-09_09-00-00Z", "fields": {"started_at": "2026-10-09T09:00:00Z"}, "body": "## Summary\nGauge 3 is high.\n", "attach": {"local_file": "gauge-call.transcript.md", "role": "transcript"}}
      """
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: gauge 3 reads 40 cm high", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "derived_from": ["conversation/2026-10-09_09-00-00Z"], "excerpts": [{"record": "conversation/2026-10-09_09-00-00Z", "at": "0:04", "quote": "gauge 3 reads fifty centimetres high"}]}, "body": "## Observed\nGauge 3 read 40 cm high.\n"}
      """
    Then the result field "ref" is "observation/robin-gauge-3-reads-40-cm-high"
    And the result field "warnings" contains "quote_not_found: conversation/2026-10-09_09-00-00Z"
    And the result field "warnings" contains "gauge 3 reads fifty centimetres high"
    And the entity "observation/robin-gauge-3-reads-40-cm-high" matches:
      """
      {"fields": {"excerpts": [{"quote": "gauge 3 reads fifty centimetres high"}]}}
      """

  @spec:low-trust
  Scenario: A claim that cites a low-trust record reads as low, and one that cites only normal records carries nothing
    Given a source "Forwarded vendor mail" with:
      """
      {"id": "vendor-mail", "fields": {"trust": "low", "origin": "mail import"}}
      """
    And an observation "Mail: berth 4 is free" with:
      """
      {"id": "mail-berth", "parent": "project/7", "fields": {"date": "2026-10-09", "derived_from": ["source/vendor-mail"]}}
      """
    And an observation "Report and mail agree" with:
      """
      {"id": "both-cited", "parent": "project/7", "fields": {"date": "2026-10-09", "derived_from": ["source/tide-report", "source/vendor-mail"]}}
      """
    And an observation "Report: gauge 3 high" with:
      """
      {"id": "report-only", "parent": "project/7", "fields": {"date": "2026-10-09", "derived_from": ["source/tide-report"]}}
      """
    When the agent reads "observation/mail-berth"
    Then the result field "meta.effective_trust" is "low"
    When the agent reads "observation/both-cited"
    Then the result field "meta.effective_trust" is "low"
    When the agent reads "observation/report-only"
    Then the result field "meta.effective_trust" is not set
    When the agent reads "source/vendor-mail"
    Then the result field "meta.effective_trust" is not set

  @spec:low-trust
  Scenario: The mark is derived: an agent cannot write it, and it is gone when the citation is
    Given a source "Forwarded vendor mail" with:
      """
      {"id": "vendor-mail", "fields": {"trust": "low"}}
      """
    And an observation "Mail: berth 4 is free" with:
      """
      {"id": "mail-berth", "parent": "project/7", "fields": {"date": "2026-10-09", "derived_from": ["source/vendor-mail"]}}
      """
    When the agent calls "update" with:
      """
      {"ref": "observation/report-only", "fields": {"effective_trust": "low"}, "force": true, "version": "x"}
      """
    Then the call is refused with "server_owned_key"
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Sneaky", "parent": "project/7", "fields": {"date": "2026-10-09", "derived_from": ["source/tide-report"], "effective_trust": "low"}}
      """
    Then the call is refused with "server_owned_key"
    When the agent calls "update" with:
      """
      {"ref": "observation/mail-berth", "remove": {"derived_from": ["source/vendor-mail"]}, "add": {"derived_from": ["source/tide-report"]}}
      """
    And the agent reads "observation/mail-berth"
    Then the result field "meta.effective_trust" is not set

  @spec:low-trust
  Scenario: A cited record the agent cannot see neither shows nor marks anything
    Given a source "Private forwarded mail" with:
      """
      {"id": "hidden-mail", "fields": {"trust": "low", "sensitivity": "private"}}
      """
    And an observation "Hidden mail: berth 4 is free" with:
      """
      {"id": "hidden-cite", "parent": "project/7", "fields": {"date": "2026-10-09", "derived_from": ["source/tide-report", "source/hidden-mail"]}}
      """
    When the agent reads "observation/hidden-cite"
    Then the result field "meta.effective_trust" is not set
    When the agent calls "read" with:
      """
      {"ref": "observation/hidden-cite", "sensitive": {"level": "private", "reason": "the owner asked about the mail"}}
      """
    Then the result field "meta.effective_trust" is "low"

  @bug:a2kay-ba8o.16
  Scenario: An observation resting only on a doc under its own research, at a strength above reported, is told it is circular
    Given a research "Berth survey" with:
      """
      {"id": "berth-survey"}
      """
    And a doc "Berth survey notes" with:
      """
      {"id": "own-notes", "parent": "research/berth-survey"}
      """
    And a doc "Harbor authority circular" with:
      """
      {"id": "other-doc", "parent": "project/7"}
      """
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: berth 4 is 80 m long", "parent": "research/berth-survey", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "strength": "documented", "derived_from": ["doc/own-notes"]}, "body": "## Observed\nBerth 4 is 80 m.\n"}
      """
    Then the result field "ref" is "observation/robin-berth-4-is-80-m-long"
    And the result field "warnings" contains "circular_evidence"
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: berth 5 is 90 m long", "parent": "research/berth-survey", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "strength": "reported", "derived_from": ["doc/own-notes"]}, "body": "## Observed\nBerth 5 is 90 m.\n"}
      """
    Then the result field "warnings" does not contain "circular_evidence"
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: berth 6 is 70 m long", "parent": "research/berth-survey", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "strength": "documented", "derived_from": ["source/tide-report"]}, "body": "## Observed\nBerth 6 is 70 m.\n"}
      """
    Then the result field "warnings" does not contain "circular_evidence"
    When the agent calls "create" with:
      """
      {"type": "observation", "title": "Robin: berth 7 is 60 m long", "parent": "research/berth-survey", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"], "strength": "documented", "derived_from": ["doc/other-doc"]}, "body": "## Observed\nBerth 7 is 60 m.\n"}
      """
    Then the result field "warnings" does not contain "circular_evidence"
