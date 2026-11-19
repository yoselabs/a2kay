@agent @spec:skill-kind @spec:entity-crud @spec:ontology-engine @spec:validation-service
Feature: Keep a skill in the knowledge base
  A skill is an instruction set an agent loads by name (ADR 0089). It is written and edited over MCP only.
  Its name is its id, its description is short enough to list on a phone, and it is served once it is active.

  Background:
    Given a fresh vault served over MCP

  Scenario: A skill with a name and a description is active
    When the agent calls "create" with:
      """
      {"type": "skill", "id": "review-a-contract", "title": "Review a contract", "fields": {"description": "Reviews a contract clause by clause. Use when the user shares a contract to check."}, "body": "## Steps\nRead each clause.\n"}
      """
    Then the entity "skill/review-a-contract" matches:
      """
      {"fields": {"status": "active"}}
      """

  Scenario: A skill that needs code names it, and a value outside the closed set is refused
    When the agent calls "create" with:
      """
      {"type": "skill", "id": "tidy-a-table", "title": "Tidy a table", "fields": {"description": "Cleans a table. Use when rows need tidying.", "requires": ["telepathy"]}, "body": "Run the script.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal suggests "code, files, web"

  Scenario: A description past 200 characters is refused with the limit, on every verb that takes it
    When the agent calls "create" with:
      """
      {"type": "skill", "id": "review-a-contract", "title": "Review a contract", "fields": {"description": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}, "body": "Steps.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "200"

  Scenario: A name past 64 characters is refused
    When the agent calls "create" with:
      """
      {"type": "skill", "id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "title": "Long name", "fields": {"description": "Does a thing. Use when asked."}, "body": "Steps.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "at most 64"

  Scenario: An update that pushes the description past 200 characters is refused
    Given the agent calls "create" with:
      """
      {"type": "skill", "id": "review-a-contract", "title": "Review a contract", "fields": {"description": "Reviews a contract. Use when asked."}, "body": "Steps.\n"}
      """
    And the agent has read "skill/review-a-contract"
    When the agent calls "update" with:
      """
      {"ref": "skill/review-a-contract", "version": "$version_read", "fields": {"description": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "200"

  Scenario: A batch refuses the over-long item and files the others
    When the agent calls "create" with:
      """
      {"type": "skill", "items": [
        {"id": "review-a-contract", "title": "Review a contract", "fields": {"description": "Reviews a contract. Use when asked."}, "body": "Steps.\n"},
        {"id": "tidy-a-table", "title": "Tidy a table", "fields": {"description": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}, "body": "Steps.\n"}
      ]}
      """
    Then the entity "skill/review-a-contract" matches:
      """
      {"fields": {"status": "active"}}
      """
    And "skill/tidy-a-table" does not exist

  Scenario: The skills view lists active skills, by name, with what each needs
    Given the agent calls "create" with:
      """
      {"type": "skill", "items": [
        {"id": "tidy-a-table", "title": "Tidy a table", "fields": {"description": "Tidies a table. Use when rows need tidying.", "requires": ["code"]}, "body": "Run it.\n"},
        {"id": "review-a-contract", "title": "Review a contract", "fields": {"description": "Reviews a contract. Use when asked."}, "body": "Steps.\n"},
        {"id": "old-habit", "title": "Old habit", "fields": {"description": "Retired. Use never.", "status": "retired"}, "body": "Steps.\n"},
        {"id": "half-done", "title": "Half done", "fields": {"description": "Not ready. Use later.", "status": "draft"}, "body": "Steps.\n"}
      ]}
      """
    When the agent calls "intro" with:
      """
      {"view": "skills"}
      """
    Then the result field "skills.total" is "2"
    And the result field "skills.skills.*.name" is "review-a-contract, tidy-a-table"
    And the result field "skills.skills.1.requires" is "code"
    And the result field "skills.skills.0.requires" is not set

  Scenario: A skill is found by what the task says and loaded with read
    Given the agent calls "create" with:
      """
      {"type": "skill", "items": [
        {"id": "tidy-a-table", "title": "Tidy a table", "fields": {"description": "Tidies a table. Use when rows need tidying."}, "body": "Run it.\n"},
        {"id": "review-a-contract", "title": "Review a contract", "fields": {"description": "Reviews a contract clause by clause. Use when the user shares a contract."}, "body": "## Steps\nRead each clause.\n"}
      ]}
      """
    When the agent calls "find" with:
      """
      {"type": "skill", "text": "check this contract clause by clause"}
      """
    Then the result field "items.0.ref" is "skill/review-a-contract"
    When the agent reads "skill/review-a-contract"
    Then the entity "skill/review-a-contract" field "body" contains "Read each clause"
