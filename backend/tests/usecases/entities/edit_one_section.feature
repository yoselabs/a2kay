@agent @spec:entity-crud @spec:optimistic-concurrency @spec:resource-retrieval
Feature: Edit one section of a long document
  An agent changes one passage of a document too long to read whole, without losing the
  sections it never saw.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and a long body:
      """
      ## Plan
      Move the harbor.
      Gauge 3 is late.
      <filler 6000>

      ## Risks
      Tide tables are wrong.
      <filler 6000>

      ## Budget
      Two million.
      Gauge 3 is late.
      <filler 6000>
      """

  Scenario: The agent reads the part it needs and edits only that text
    When the agent reads "project/7"
    Then the result field "meta.version" ends with "~part"
    When the agent reads section "risks" of "project/7"
    Then the section text contains "Tide tables are wrong."
    When the agent calls "update" with:
      """
      {"ref": "project/7", "version": "$version_read", "edits": [{"old_string": "Tide tables are wrong.", "new_string": "Tide tables were fixed."}]}
      """
    And the agent reads section "*" of "project/7"
    Then the section text contains "Tide tables were fixed."
    And the section text does not contain "Tide tables are wrong."
    And the section text contains "Two million."

  Scenario: A whole body sent with the version of a cut read is refused
    When the agent reads "project/7"
    And the agent calls "update" with:
      """
      {"ref": "project/7", "version": "$version_read", "body": "## Plan\nMove the harbor.\n"}
      """
    Then the call is refused with "invalid_argument"
    And the refusal matches:
      """
      {"details": {"argument": "body", "reason": "partial_read"}}
      """
    And the refusal field "message" contains "over about 12 KB reads as its lead and an outline"
    And the refusal field "message" contains "ends in ~part"
    When the agent calls "update" with:
      """
      {"items": [{"ref": "project/7", "version": "$version_read", "body": "## Plan\nMove the harbor.\n"}]}
      """
    Then the result field "results.0.message" contains "over about 12 KB reads as its lead and an outline"
    When the agent reads section "*" of "project/7"
    Then the section text contains "Two million."

  @bug:a2kay-p0h0.84
  Scenario: Stripping the cut marker from the version does not let a whole body through
    When the agent reads "project/7"
    And the agent calls "update" with:
      """
      {"ref": "project/7", "version": "${version_read%~part}", "body": "## Plan\nMove the harbor.\n"}
      """
    Then the call is refused with "version_conflict"
    When the agent reads section "*" of "project/7"
    Then the section text contains "Two million."

  Scenario: Text that occurs twice is refused unless every occurrence is meant
    When the agent calls "update" with:
      """
      {"ref": "project/7", "edits": [{"old_string": "Gauge 3 is late.", "new_string": "Gauge 3 arrived."}]}
      """
    Then the call is refused with "invalid_argument"
    And the refusal matches:
      """
      {"details": {"argument": "edits", "found": 2}}
      """
    When the agent calls "update" with:
      """
      {"ref": "project/7", "edits": [{"old_string": "Gauge 3 is late.", "new_string": "Gauge 3 arrived.", "replace_all": true}]}
      """
    And the agent reads section "*" of "project/7"
    Then the section text does not contain "Gauge 3 is late."
    And the section text contains "Gauge 3 arrived."

  @bug:a2kay-c07
  Scenario: A body encoded one time too many is refused
    Given a project "Dock rebuild" with id "14" and body:
      """
      ## Plan
      Build the dock.
      """
    When the agent calls "update" with:
      """
      {"ref": "project/14", "body": "## Plan\\nBuild the new dock.\\n"}
      """
    Then the call is refused with "double_escaped_body"
    When the agent reads section "*" of "project/14"
    Then the section text contains "Build the dock."

  @bug:a2kay-p0h0.98
  Scenario: A one-line edit with plain double quotes is accepted
    Given a project "Dock rebuild" with id "14" and body:
      """
      ## Plan
      Build the dock.
      """
    When the agent calls "update" with:
      """
      {"ref": "project/14", "edits": [{"old_string": "Build the dock.", "new_string": "Build the \"east\" dock."}]}
      """
    And the agent reads section "*" of "project/14"
    Then the section text contains "Build the "east" dock."
