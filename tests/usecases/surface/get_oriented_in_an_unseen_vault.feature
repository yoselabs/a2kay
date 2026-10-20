@agent @spec:discovery-handshake @spec:mcp-surface @spec:mcp-resources @spec:self-correcting-errors
Feature: Get oriented in a vault I have never seen
  A cold agent learns whose vault this is, what it holds and which call answers a common
  question, before it reads or writes anything.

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

  Scenario: The agent reads the map and runs the route for its question
    When the agent calls "intro" with:
      """
      {}
      """
    Then the result matches:
      """
      {"map": {"kinds": [{"kind": "decision", "count": 3, "live": 2}]}}
      """
    When the agent runs the route "What is live now?"
    Then the results are "decision/3, decision/2"

  Scenario: Before writing, the agent learns one kind's fields and where it nests
    When the agent calls "intro" with:
      """
      {}
      """
    And the agent runs the route "What fields does a decision have?"
    Then the result matches:
      """
      {"kind": {"kind": "decision", "fields": [{"name": "status", "enum": ["tentative", "accepted", "superseded", "reversed"]}]}}
      """
    And the result field "kind.parents.*.kind" is "project, research"

  Scenario: Before placing a child, the agent learns what may live under a kind
    When the agent calls "intro" with:
      """
      {"kind": "project"}
      """
    Then the result field "kind.children.*.kind" contains "decision"
    And the result field "kind.children.*.kind" contains "journal"

  @bug:a2kay-6x01.5
  Scenario: Before filing, the agent learns several kinds in one call, without the fields every kind shares
    When the agent calls "intro" with:
      """
      {"kind": "decision"}
      """
    Then the result field "kind.fields.*.name" contains "aliases"
    And the result field "kind.attach" is set
    When the agent calls "intro" with:
      """
      {"kind": ["conversation", "observation", "decision"], "omit_base": true}
      """
    Then the result field "kinds.*.kind" is "conversation, observation, decision"
    And the result field "kinds.2.fields.*.name" contains "decided_by"
    And the result field "kinds.2.fields.*.name" does not contain "aliases"
    And the result field "kinds.2.attach" is not set
    And the result is under 10500 bytes

  @bug:a2kay-wl94.4
  Scenario: Kinds learned in one call share a rule once, not once per kind
    When the agent calls "intro" with:
      """
      {"kind": ["observation", "conversation", "doc"], "omit_base": true}
      """
    Then the result field "kinds.0.constitution" contains "Decompose only on reference"
    And the result field "kinds.1.constitution" is not set
    And the result field "kinds.2.constitution" does not contain "Decompose only on reference"

  Scenario: A vault with no owner profile says so and how to make one
    When the agent calls "intro" with:
      """
      {}
      """
    Then the result field "user.status" is "missing"
    And the result field "user.fix" is set

  Scenario: A vault with an owner profile names the owner
    Given a profile "Dana Reyes" with:
      """
      {"id": "me"}
      """
    When the agent calls "intro" with:
      """
      {"sections": ["user"]}
      """
    Then the result matches:
      """
      {"user": {"status": "ok", "name": "Dana Reyes"}}
      """

  Scenario: A kernel vault's rules open with the analyst's-notebook brief, and no note to the file's author is sent
    When the agent calls "intro" with:
      """
      {"sections": ["copilot", "constitution"]}
      """
    Then the result field "constitution.plugin_rules" starts with "This is an analyst's notebook: observations are logged"
    And the result field "constitution.plugin_rules" contains "Documents are ours (`doc`), theirs (`source`)"
    And the result field "constitution.plugin_rules" contains "is an observation `attributed_to` them, never an assessment"
    And the result field "constitution.plugin_rules" does not contain "<!--"
    And the result field "constitution.vault_rules" is not set
    And the result field "copilot.text" does not contain "<!--"

  Scenario: The kernel's rules tell the agent to report a rule that does not fit instead of inventing a value
    When the agent calls "intro" with:
      """
      {"sections": ["constitution"]}
      """
    Then the result field "constitution.plugin_rules" contains "call `feedback`"
    And the result field "constitution.plugin_rules" contains "never invent a value"

  Scenario: The kernel's rules come from a2kay, always current, and the vault's file adds only the owner's own
    Given the owner puts the file ".a2kay/constitution.md" in the vault containing:
      """
      ## global

      Harbor notes name the berth first.

      ## strength

      - A tide table is measured, never estimated.
      """
    When the agent calls "intro" with:
      """
      {"sections": ["constitution"]}
      """
    Then the result field "constitution.plugin_rules" starts with "This is an analyst's notebook"
    And the result field "constitution.vault_rules" is "Harbor notes name the berth first."
    And the result field "constitution.scopes" contains "nature"
    And the result field "constitution.scopes" contains "strength"
    When the agent calls "intro" with:
      """
      {"kind": "observation"}
      """
    Then the result field "kind.constitution" contains "An observation passes five tests, in order"
    And the result field "kind.constitution" contains "Strength describes the evidence"
    And the result field "kind.constitution" contains "A tide table is measured, never estimated."

  Scenario: Before logging an observation, the agent reads the five tests it must pass
    When the agent calls "intro" with:
      """
      {"kind": "observation"}
      """
    Then the result field "kind.constitution" contains "An observation passes five tests, in order"
    And the result field "kind.constitution" contains "set `last_seen`"
    And the result field "kind.constitution" does not contain "**`source` is shared; `doc` is owned.**"
    When the agent calls "intro" with:
      """
      {"kind": "doc"}
      """
    Then the result field "kind.constitution" contains "**`source` is shared; `doc` is owned.**"
    And the result field "kind.constitution" does not contain "five tests"

  Scenario: The rules the engine ships come before the vault's own, and a vault may switch them off
    Given the owner puts the file ".a2kay/constitution.md" in the vault containing:
      """
      ## global

      Harbor notes name the berth first.
      """
    When the agent calls "intro" with:
      """
      {"sections": ["constitution"]}
      """
    Then the result field "constitution.engine_rules" contains "admission ladder"
    And the result field "constitution.engine_rules" contains "three gates"
    And the result field "constitution.engine_rules" contains "Writing entities"
    And the result field "constitution.vault_rules" contains "name the berth first"
    Given the owner puts the file ".a2kay/config.yml" in the vault containing:
      """
      engine_constitution: false
      """
    When the agent calls "intro" with:
      """
      {"sections": ["constitution"]}
      """
    Then the result field "constitution.engine_rules" is not set
    And the result field "constitution.vault_rules" contains "name the berth first"

  @bug:a2kay-a7sw
  Scenario: An argument the tool no longer has says the client's tool list is stale
    When the agent calls "intro" with:
      """
      {"max_entities_per_section": 3}
      """
    Then the call is refused with "unknown_argument"
    And the refusal field "details.argument" is "max_entities_per_section"
    And the refusal field "hint" contains "/mcp"

  Scenario: An intro section that does not exist is refused with the ones that do
    When the agent calls "intro" with:
      """
      {"sections": ["memory"]}
      """
    Then the call is refused with "invalid_argument"
    And the refusal allows "copilot, user, map, skills, ontology, empty, stats, constitution, asks"

  Scenario: A kind that does not exist is refused
    When the agent calls "intro" with:
      """
      {"kind": "starship"}
      """
    Then the call is refused with "unknown_type"
    When the agent calls "intro" with:
      """
      {"kind": ["decision", "starship"]}
      """
    Then the call is refused with "unknown_type"

  Scenario: A client that browses resources instead of calling find sees the same entities
    When the agent reads resource "kay://entity/project"
    Then the result field "text" contains "| project/7 | Harbor migration |"
    When the agent reads resource "kay://entity/starship"
    Then the refusal field "message" contains "unknown_type"
