@agent @spec:register-kind @spec:ontology-engine @spec:validation-service
Feature: Keep a list whose items carry their own fields
  A shopping list, a bicycle shed or a toy box is a list that says which fields each item
  has, not a kind of its own. The items are checked against what their list declares
  (ADR 0042 item 12).

  Background:
    Given a fresh vault served over MCP
    And a list "Groceries" with:
      """
      {"id": "groceries", "fields": {"item_fields": [
        {"name": "quantity", "type": "int", "required": true},
        {"name": "store", "type": "string"}
      ]}}
      """

  Scenario: An item carries the fields its list declares
    When the agent calls "create" with:
      """
      {"type": "list_item", "title": "Milk", "parent": "list/groceries", "fields": {"quantity": 2, "store": "Corner shop"}, "body": "Notes on Milk.\n"}
      """
    Then the entity "list_item/1" matches:
      """
      {"fields": {"quantity": 2, "store": "Corner shop"}}
      """

  Scenario: A value of the wrong type is refused on create and on update
    When the agent calls "create" with:
      """
      {"type": "list_item", "title": "Milk", "parent": "list/groceries", "fields": {"quantity": "two"}, "body": "Notes on Milk.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "wrong_type", "field": "quantity"}]}}
      """
    Given a list_item "Eggs" with:
      """
      {"parent": "list/groceries", "fields": {"quantity": 12}}
      """
    When the agent calls "update" with:
      """
      {"ref": "list_item/1", "fields": {"quantity": "a dozen"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "wrong_type", "field": "quantity"}]}}
      """

  Scenario: A field the list does not declare is refused with the names it does
    When the agent calls "create" with:
      """
      {"type": "list_item", "title": "Milk", "parent": "list/groceries", "fields": {"quantity": 1, "colour": "white"}, "body": "Notes on Milk.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "undeclared_field", "field": "colour"}]}}
      """
    And the refusal suggests "quantity, store"

  Scenario: The item's contract says its list's item_fields are the item's own top-level fields
    When the agent calls "intro" with:
      """
      {"kinds": ["list_item"], "purpose": "write"}
      """
    Then the result field "kinds.0.guidance" contains "item_fields"
    And the result field "kinds.0.guidance" contains "top-level fields"
    And the result field "kinds.0.guidance" contains "not in extra"

  Scenario: A field the list declares, sent inside extra, is refused naming the list's item_fields
    When the agent calls "create" with:
      """
      {"type": "list_item", "title": "Milk", "parent": "list/groceries", "fields": {"quantity": 1, "extra": {"store": "Corner shop"}}, "body": "Notes on Milk.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "known_key_in_extra", "key": "store", "item_fields": ["quantity", "store"]}]}}
      """
    And the refusal field "message" contains "item_fields of list/groceries"
    And "list_item/1" does not exist

  Scenario: A field the list requires cannot be left out
    When the agent calls "create" with:
      """
      {"type": "list_item", "title": "Milk", "parent": "list/groceries", "fields": {"store": "Corner shop"}, "body": "Notes on Milk.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "required_field", "field": "quantity"}]}}
      """

  Scenario: A list that declares nothing takes plain items
    Given a list "Reading" with:
      """
      {"id": "reading"}
      """
    When the agent calls "create" with:
      """
      {"type": "list_item", "title": "Moby Dick", "parent": "list/reading", "fields": {"status": "open"}, "body": "Notes on Moby Dick.\n"}
      """
    Then the result field "ref" is "list_item/1"

  Scenario: An item field named like a field the vault already types otherwise is refused
    When the agent calls "create" with:
      """
      {"type": "list", "title": "Bikes", "fields": {"item_fields": [{"name": "status", "type": "int"}]}, "body": "Notes on Bikes.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "field_type_clash", "field": "item_fields"}]}}
      """

  Scenario: An item field typed float takes a number and keeps one type per field name
    Given a list "Deli" with:
      """
      {"id": "deli", "fields": {"item_fields": [{"name": "price", "type": "float"}]}}
      """
    When the agent calls "create" with:
      """
      {"type": "list_item", "title": "Cheese", "parent": "list/deli", "fields": {"price": 2.5}, "body": "Notes on Cheese.\n"}
      """
    Then the entity "list_item/1" matches:
      """
      {"fields": {"price": 2.5}}
      """
    When the agent calls "create" with:
      """
      {"type": "list_item", "title": "Ham", "parent": "list/deli", "fields": {"price": "cheap"}, "body": "Notes on Ham.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "wrong_type", "field": "price", "expected": "a number"}]}}
      """
    When the agent calls "create" with:
      """
      {"type": "list", "title": "Bakery", "fields": {"item_fields": [{"name": "status", "type": "float"}]}, "body": "Notes on Bakery.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal matches:
      """
      {"details": {"findings": [{"check": "field_type_clash", "field": "item_fields"}]}}
      """
