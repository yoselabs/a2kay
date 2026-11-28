@agent @spec:ontology-packs @spec:entity-crud @spec:discovery-handshake @spec:read-only-verbs
Feature: Add a plugin's fields to a person
  A plugin that tracks contacts adds its fields to a person instead of a kind of its own.
  Writing one of them makes the person a contact; clearing the last makes her a plain
  person again. The agent never attaches anything by hand (ADR 0042 item 11).

  Background:
    Given a fresh vault served over MCP with the test plugin "crm"
    And a person "Robin Vale" with:
      """
      {"id": "robin"}
      """

  Scenario: Writing a plugin's field makes the person a contact, and a plain read only names it
    When the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"crm.stage": "warm", "crm.last_contact": "2026-10-01"}}
      """
    And the agent reads "person/robin"
    Then the result field "meta.aspects" is "crm.contact"
    And the result field "fields" does not contain "crm.stage"
    And the result field "fields" does not contain "crm.last_contact"

  Scenario: Reading the aspect shows its fields and nothing else
    Given the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"crm.stage": "warm", "crm.last_contact": "2026-10-01"}}
      """
    When the agent calls "read" with:
      """
      {"ref": "person/robin", "aspect": "crm.contact"}
      """
    Then the result matches:
      """
      {"aspect": "crm.contact", "fields": {"crm.stage": "warm", "crm.last_contact": "2026-10-01"}}
      """
    And the result field "meta.version" ends with "~part"
    And the result field "body" is ""

  Scenario: The whole read has the aspect's fields too
    Given the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"crm.stage": "hot"}}
      """
    When the agent reads section "*" of "person/robin"
    Then the result field "fields" contains "crm.stage"

  Scenario: A person created with a plugin's field is a contact from the start
    When the agent calls "create" with:
      """
      {"type": "person", "title": "Kai Moreno", "id": "kai", "fields": {"crm.stage": "cold"}}
      """
    And the agent reads "person/kai"
    Then the result field "meta.aspects" is "crm.contact"

  Scenario: Clearing the last field makes her a plain person again
    Given the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"crm.stage": "warm", "crm.last_contact": "2026-10-01"}}
      """
    When the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"crm.stage": null}}
      """
    And the agent reads "person/robin"
    Then the result field "meta.aspects" is "crm.contact"
    When the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"crm.last_contact": null}}
      """
    And the agent reads "person/robin"
    Then the result field "meta.aspects" is not set

  Scenario: A misspelled plugin field is refused with the valid names
    When the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"crm.stge": "warm"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal suggests "crm.stage, crm.last_contact"

  Scenario: A bare name of a plugin's field is refused with the valid names
    When the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"stage": "warm"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal suggests "crm.stage"

  Scenario: The agent cannot write the aspects list
    When the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"aspects": ["crm.contact"]}}
      """
    Then the call is refused with "server_owned_key"
    When the agent calls "create" with:
      """
      {"type": "person", "title": "Kai Moreno", "fields": {"aspects": ["crm.contact"]}}
      """
    Then the call is refused with "server_owned_key"

  Scenario: The kind's intro lists the aspects that may attach, with their fields
    When the agent calls "intro" with:
      """
      {"kinds": ["person"], "purpose": "write"}
      """
    Then the result matches:
      """
      {"kinds": [{"aspects": [{"name": "crm.contact", "fields": [{"name": "crm.stage"}, {"name": "crm.last_contact"}]}]}]}
      """
    And the result field "kinds.0.fields.*.name" does not contain "crm.stage"

  Scenario: An aspect the kind cannot take is refused with the ones it can
    When the agent calls "read" with:
      """
      {"ref": "person/robin", "aspect": "crm"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal allows "crm.contact"
    Given a project "Harbor migration" with:
      """
      {"id": "7"}
      """
    When the agent calls "read" with:
      """
      {"ref": "project/7", "aspect": "crm.contact"}
      """
    Then the call is refused with "invalid_argument"

  Scenario: Finding by aspect lists only the contacts
    Given a person "Kai Moreno" with:
      """
      {"id": "kai", "fields": {"crm.stage": "cold"}}
      """
    When the agent calls "find" with:
      """
      {"type": "person", "aspect": "crm.contact"}
      """
    Then the results are "person/kai"
    When the agent calls "find" with:
      """
      {"type": "person", "where": {"crm.stage": "cold"}}
      """
    Then the results are "person/kai"

  Scenario: A find can show a plugin's field as a column
    Given a person "Kai Moreno" with:
      """
      {"id": "kai", "fields": {"crm.stage": "cold"}}
      """
    When the agent calls "find" with:
      """
      {"type": "person", "aspect": "crm.contact", "fields": ["crm.stage"]}
      """
    Then the result matches:
      """
      {"items": [{"ref": "person/kai", "fields": {"crm.stage": "cold"}}]}
      """
    When the agent calls "find" with:
      """
      {"type": "person", "fields": ["crm.stge"]}
      """
    Then the call is refused with "invalid_argument"
    And the refusal suggests "crm.stage"

  Scenario: Finding by an aspect no plugin declares is refused with the aspects there are
    When the agent calls "find" with:
      """
      {"type": "person", "aspect": "crm"}
      """
    Then the call is refused with "invalid_filter"
    And the refusal suggests "crm.contact"

  Scenario: A wrong value for a plugin's field is refused like any other
    When the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"crm.stage": "lukewarm"}}
      """
    Then the call is refused with "validation_failed"

  Scenario: Discovery enriches the existing person with an aspect instead of creating a duplicate
    When the agent calls "intro" with:
      """
      {"plugin": "crm", "group": "other", "purpose": "write"}
      """
    Then the result field "catalog.items.0.applies_to" contains "person"
    When the agent calls "intro" with:
      """
      {"kinds": ["person"], "purpose": "write"}
      """
    Then the result field "kinds.0.aspects.0.name" is "crm.contact"
    When the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"crm.stage": "warm"}}
      """
    And the agent calls "find" with:
      """
      {"type": "person", "aspect": "crm.contact"}
      """
    Then the results are "person/robin"
