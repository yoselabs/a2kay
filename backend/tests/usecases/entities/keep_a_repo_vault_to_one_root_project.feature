@agent @spec:ontology-packs @spec:entity-crud @spec:vault-layout
Feature: Keep a repo vault to one root project
  A vault in a project repository names its root project in its config. The vault holds that
  one project, and what lives under a project nests under it unless the agent says otherwise.

  Background:
    Given a fresh vault served over MCP
    And a person "Robin Vale" with:
      """
      {"id": "robin"}
      """
    And the owner puts the file ".a2kay/config.yml" in the vault containing:
      """
      root: project/harbor-migration
      """

  Scenario: What lives under a project goes under the root when no parent is given
    Given a project "Harbor migration" with:
      """
      {"id": "harbor-migration"}
      """
    When the agent calls "create" with:
      """
      {"type": "decision", "title": "Adopt tide gauges", "fields": {"source_lost": "fixture", "status": "accepted", "date": "2026-10-13", "decided_by": "person/robin"}, "body": "Notes on Adopt tide gauges.\n"}
      """
    Then the entity "decision/1" field "ancestors.-1.ref" is "project/harbor-migration"

  Scenario: A kind that may also sit at the root stays there
    Given a project "Harbor migration" with:
      """
      {"id": "harbor-migration"}
      """
    When the agent calls "create" with:
      """
      {"type": "assessment", "fields": {"source_lost": "fixture"}, "title": "Gauges drift in winter", "id": "31", "body": "Notes on Gauges drift in winter.\n"}
      """
    Then the entity "assessment/31" field "ancestors" has 0 items

  Scenario: A second project is refused and the root is named
    Given a project "Harbor migration" with:
      """
      {"id": "harbor-migration"}
      """
    When the agent calls "create" with:
      """
      {"type": "project", "title": "Dock rebuild", "id": "dock-rebuild", "body": "Notes on Dock rebuild.\n"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.root" is "project/harbor-migration"
    And the refusal field "hint" contains "under project/harbor-migration"

  Scenario: Before the root exists, the refusal says how to create it
    When the agent calls "create" with:
      """
      {"type": "project", "title": "Dock rebuild", "id": "dock-rebuild", "body": "Notes on Dock rebuild.\n"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "hint" contains "harbor-migration"

  Scenario: A root that is not a project slug is refused
    Given the owner puts the file ".a2kay/config.yml" in the vault containing:
      """
      root: Harbor Migration
      """
    When the agent calls "create" with:
      """
      {"type": "project", "title": "Harbor migration", "id": "harbor-migration", "body": "Notes on Harbor migration.\n"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "root must name a project"
