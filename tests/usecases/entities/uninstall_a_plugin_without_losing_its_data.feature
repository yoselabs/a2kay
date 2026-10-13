@agent @spec:ontology-packs @spec:entity-crud @spec:read-only-verbs
Feature: Uninstall a plugin without losing its data
  The owner removes a plugin by mistake or for a while. The fields it added to people stay in
  their files, out of the way of a plain read and safe from every other write, until the plugin
  is back (ADR 0042 item 11).

  Background:
    Given a fresh vault served over MCP with the test plugin "crm"
    And a person "Robin Vale" with:
      """
      {"id": "robin", "fields": {"crm.stage": "warm", "crm.last_contact": "2026-10-01"}}
      """

  Scenario: The fields survive an uninstall and another write, and a reinstall brings them back
    When the owner removes the test plugin "crm"
    And the agent calls "update" with:
      """
      {"ref": "person/robin", "title": "Robin Vale-Kerr"}
      """
    And the agent reads "person/robin"
    Then the result field "title" is "Robin Vale-Kerr"
    And the result field "fields" does not contain "crm.stage"
    And the result field "omitted_fields" contains "crm.stage"
    And the result field "meta.aspects" is "crm.contact"
    When the agent reads section "*" of "person/robin"
    Then the result matches:
      """
      {"fields": {"crm.stage": "warm", "crm.last_contact": "2026-10-01"}}
      """
    When the owner installs the test plugin "crm"
    And the agent calls "read" with:
      """
      {"ref": "person/robin", "aspect": "crm.contact"}
      """
    Then the result matches:
      """
      {"fields": {"crm.stage": "warm", "crm.last_contact": "2026-10-01"}}
      """
    When the agent reads "person/robin"
    Then the result field "fields" does not contain "crm.stage"
    And the result field "meta.aspects" is "crm.contact"

  Scenario: A removed plugin's field cannot be written until it is installed again
    Given the owner removes the test plugin "crm"
    When the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"crm.stage": "hot"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "plugin_not_installed"
    When the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"crm.stage": null}}
      """
    Then the call is refused with "validation_failed"
    When the agent calls "create" with:
      """
      {"type": "person", "title": "Kai Moreno", "id": "kai", "fields": {"crm.stage": "cold"}}
      """
    Then the call is refused with "validation_failed"
    When the owner installs the test plugin "crm"
    And the agent calls "update" with:
      """
      {"ref": "person/robin", "fields": {"crm.stage": "hot"}}
      """
    And the agent reads section "*" of "person/robin"
    Then the result matches:
      """
      {"fields": {"crm.stage": "hot"}}
      """

  Scenario: The owner's doctor notes the missing plugin once
    Given a person "Kai Moreno" with:
      """
      {"id": "kai", "fields": {"crm.stage": "cold"}}
      """
    And the owner removes the test plugin "crm"
    When the owner runs "a2kay doctor"
    Then the exit code is "0"
    And the output contains "crm: not installed; 2 entities keep its fields"
