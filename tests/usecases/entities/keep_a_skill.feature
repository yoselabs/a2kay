@agent @spec:skill-kind @spec:entity-crud @spec:ontology-engine @spec:validation-service
Feature: Keep a skill in the knowledge base
  A skill is an instruction set an agent loads by name (ADR 0091). It is written and edited over MCP only. It starts as a
  draft; the owner makes it active when it is ready, and only active skills are listed by intro. find returns every status.

  Background:
    Given a fresh vault served over MCP

  Scenario: A skill with a name and a description starts as a draft
    When the agent calls "create" with:
      """
      {"type": "skill", "id": "review-a-contract", "title": "Review a contract", "fields": {"description": "Reviews a contract clause by clause. Use when the user shares a contract to check."}, "body": "## Steps\nRead each clause.\n"}
      """
    Then the entity "skill/review-a-contract" matches:
      """
      {"fields": {"status": "draft"}}
      """

  Scenario: A description past 1024 characters is refused with the limit, on every verb that takes it
    When the agent calls "create" with:
      """
      {"type": "skill", "id": "review-a-contract", "title": "Review a contract", "fields": {"description": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}, "body": "Steps.\n"}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "1024"

  Scenario: An update that pushes the description past 1024 characters is refused
    Given the agent calls "create" with:
      """
      {"type": "skill", "id": "review-a-contract", "title": "Review a contract", "fields": {"description": "Reviews a contract. Use when asked."}, "body": "Steps.\n"}
      """
    And the agent has read "skill/review-a-contract"
    When the agent calls "update" with:
      """
      {"ref": "skill/review-a-contract", "version": "$version_read", "fields": {"description": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}}
      """
    Then the call is refused with "validation_failed"
    And the refusal field "message" contains "1024"

  Scenario: A batch refuses the over-long item and files the others
    When the agent calls "create" with:
      """
      {"type": "skill", "items": [
        {"id": "review-a-contract", "title": "Review a contract", "fields": {"description": "Reviews a contract. Use when asked."}, "body": "Steps.\n"},
        {"id": "tidy-a-table", "title": "Tidy a table", "fields": {"description": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}, "body": "Steps.\n"}
      ]}
      """
    Then the entity "skill/review-a-contract" matches:
      """
      {"fields": {"status": "draft"}}
      """
    And "skill/tidy-a-table" does not exist

  Scenario: The skills view lists active skills only, by name
    Given the agent calls "create" with:
      """
      {"type": "skill", "items": [
        {"id": "tidy-a-table", "title": "Tidy a table", "fields": {"description": "Tidies a table. Use when rows need tidying.", "status": "active"}, "body": "Run it.\n"},
        {"id": "review-a-contract", "title": "Review a contract", "fields": {"description": "Reviews a contract. Use when asked.", "status": "active"}, "body": "Steps.\n"},
        {"id": "old-habit", "title": "Old habit", "fields": {"description": "Retired. Use never.", "status": "retired"}, "body": "Steps.\n"},
        {"id": "half-done", "title": "Half done", "fields": {"description": "Not ready. Use later."}, "body": "Steps.\n"}
      ]}
      """
    When the agent calls "intro" with:
      """
      {"view": "skills"}
      """
    Then the result field "skills.total" is "2"
    And the result field "skills.skills.*.name" is "review-a-contract, tidy-a-table"

  Scenario: find searches the title and body, returns a skill of any status, and shows its description on the row
    Given the agent calls "create" with:
      """
      {"type": "skill", "items": [
        {"id": "review-a-contract", "title": "Review a contract", "fields": {"description": "Checks a contract. Use when the user shares a contract.", "status": "active"}, "body": "## Steps\nRead each clause.\n"},
        {"id": "half-done", "title": "Half done", "fields": {"description": "Checks a contract draft. Use later."}, "body": "## Steps\nRead each clause of the draft.\n"}
      ]}
      """
    When the agent calls "find" with:
      """
      {"type": "skill", "text": "clause"}
      """
    Then the result field "items" contains "skill/review-a-contract"
    And the result field "items" contains "skill/half-done"
    And the result field "items" contains "Checks a contract. Use when the user shares a contract."
    And the result field "items" contains "active"

  Scenario: A skill is loaded with read
    Given the agent calls "create" with:
      """
      {"type": "skill", "id": "review-a-contract", "title": "Review a contract", "fields": {"description": "Checks a contract. Use when asked."}, "body": "## Steps\nRead each clause.\n"}
      """
    When the agent reads "skill/review-a-contract"
    Then the entity "skill/review-a-contract" field "body" contains "Read each clause"

  Scenario: A skill's supporting file is an ordinary attachment, read back as text
    Given a local file "checklist.md" containing:
      """
      # Checklist
      - Parties are named.
      """
    And the agent calls "create" with:
      """
      {"type": "skill", "id": "review-a-contract", "title": "Review a contract", "fields": {"description": "Checks a contract. Use when asked."}, "body": "See the checklist attachment.\n"}
      """
    When the agent attaches "checklist.md" to "skill/review-a-contract"
    Then "skill/review-a-contract" has attachment "checklist.md" of type "text/markdown"
    When the agent reads attachment "checklist.md" of "skill/review-a-contract" as text
    Then the text is:
      """
      # Checklist
      - Parties are named.
      """
