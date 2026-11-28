@agent @spec:entity-crud @spec:vault-layout @spec:id-links
Feature: Move an entity to another project
  An agent refiles something under the project it really belongs to; everything that links
  to it keeps working.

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
    And a project "Dock rebuild" with id "14" and body:
      """
      ## Plan
      Build the dock.
      """
    And an option "Use tide gauges" with:
      """
      {"id": "9", "parent": "project/7"}
      """
    And a decision "Adopt tide gauges" with:
      """
      {"parent": "project/7", "fields": {"chooses": ["option/9"], "decided_by": "person/robin"}}
      """

  Scenario: A moved option keeps its ref and the decision that chose it
    When the agent calls "update" with:
      """
      {"ref": "option/9", "parent": "project/14"}
      """
    Then the entity "option/9" field "ancestors.-1.ref" is "project/14"
    And the entity "decision/1" matches:
      """
      {"fields": {"chooses": [{"ref": "option/9", "title": "Use tide gauges"}]}}
      """
    And the entity "option/9" matches:
      """
      {"links": [{"dir": "in", "ref": "decision/1", "edge": "chooses"}]}
      """

  Scenario: The new parent may be named by its title
    When the agent calls "update" with:
      """
      {"ref": "option/9", "parent": "Dock rebuild"}
      """
    Then the entity "option/9" field "ancestors.-1.ref" is "project/14"

  @bug:a2kay-6w8
  Scenario: A moved entity's attachments move with it
    Given a doc "Harbor brief" with:
      """
      {"id": "brief", "parent": "project/7"}
      """
    And a local file "notes.txt" containing:
      """
      Gauge 3 sits on the north pier.
      """
    When the agent attaches "notes.txt" to "doc/brief"
    And the agent calls "update" with:
      """
      {"ref": "doc/brief", "parent": "project/14"}
      """
    And the agent reads attachment "notes.txt" of "doc/brief" as text
    Then the text is:
      """
      Gauge 3 sits on the north pier.
      """

  @bug:a2kay-a08
  Scenario: Moving one doc leaves its siblings where they were
    Given a doc "Harbor brief" with:
      """
      {"id": "brief", "parent": "project/7"}
      """
    And a doc "Harbor estimate" with:
      """
      {"id": "estimate", "parent": "project/7"}
      """
    When the agent calls "update" with:
      """
      {"ref": "doc/brief", "parent": "project/14"}
      """
    Then the entity "doc/brief" field "ancestors.-1.ref" is "project/14"
    And the entity "doc/estimate" field "ancestors.-1.ref" is "project/7"

  Scenario: An org, a kernel kind, can hold a doc in any vault
    Given an org "Acme" with:
      """
      {"id": "acme"}
      """
    And a doc "Harbor brief" with:
      """
      {"id": "brief", "parent": "project/7"}
      """
    When the agent calls "update" with:
      """
      {"ref": "doc/brief", "parent": "org/acme"}
      """
    Then the entity "doc/brief" field "ancestors.-1.ref" is "org/acme"

  Scenario: A parent that cannot hold the kind is refused and nothing moves
    When the agent calls "update" with:
      """
      {"ref": "decision/1", "parent": "option/9"}
      """
    Then the call is refused with "child_type_not_permitted"
    And the entity "decision/1" field "ancestors.-1.ref" is "project/7"
