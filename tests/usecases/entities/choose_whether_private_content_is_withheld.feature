@agent @spec:entity-sensitivity @spec:mcp-surface
Feature: Choose whether private content is withheld
  The vault's `.a2kay/config.yml` says `sensitivity: on` or `off`. Off is the default: every agent sees every
  entity, the `sensitive` argument is not offered, and no reply counts anything as withheld. On, a private or
  restricted entity is withheld until the call opts in. The marks already written in files stay as they are
  either way: switching the setting changes what is enforced, never the data.

  @bug:a2kay-ba8o.41
  Scenario: With the default (off), a private person is found and read without opting in
    Given a fresh vault served over MCP
    And a person "Robin Vale" with:
      """
      {"id": "robin", "fields": {"relationship": {"status": "close colleague"}}}
      """
    And a project "Salaries" with:
      """
      {"id": "11", "fields": {"sensitivity": "private"}, "body": "## Notes\nThe tide of salaries rises.\n"}
      """
    When the agent finds "tide"
    Then "project/11" is among the results
    And the result field "withheld" is not set
    And the result field "withheld_kinds" is not set
    When the agent reads "person/robin"
    Then the result field "fields.relationship.status" is "close colleague"
    And the result field "withheld_fields" is not set
    And the result field "sensitivity" is not set
    When the agent reads "project/11"
    Then the result field "ref" is "project/11"
    And the result field "sensitivity" is not set

  @bug:a2kay-ba8o.41
  Scenario: With it off, the tools do not offer the sensitive argument
    Given a fresh vault served over MCP
    Then the tool list field "find.sensitive" is not set
    And the tool list field "read.sensitive" is not set

  @bug:a2kay-ba8o.41
  Scenario: With it off, a stale client's sensitive argument is refused by name, and one inside a batch is ignored without asking the owner
    Given a fresh vault served over MCP
    And a project "Wellness" with:
      """
      {"id": "12", "fields": {"sensitivity": "restricted"}, "body": "## Notes\nThe lab panel is normal.\n"}
      """
    When the agent calls "read" with:
      """
      {"ref": "project/12", "sensitive": {"level": "restricted", "reason": "the owner asked about the panel"}}
      """
    Then the call is refused with "unknown_argument"
    When the agent calls "read" with:
      """
      {"refs": [{"ref": "project/12", "sensitive": {"level": "restricted", "reason": "the owner asked about the panel"}}]}
      """
    Then the result field "results.0.ref" is "project/12"

  @bug:a2kay-ba8o.41
  Scenario: With it on, a private entity is withheld and counted until the call opts in
    Given a fresh vault served over MCP, with sensitivity on
    And a person "Robin Vale" with:
      """
      {"id": "robin", "fields": {"relationship": {"status": "close colleague"}}}
      """
    And a project "Salaries" with:
      """
      {"id": "11", "fields": {"sensitivity": "private"}, "body": "## Notes\nThe tide of salaries rises.\n"}
      """
    Then the tool list field "find.sensitive" is set
    And the tool list field "read.sensitive" is set
    When the agent finds "tide"
    Then "project/11" is not among the results
    And the result field "withheld" is "1"
    When the agent reads "person/robin"
    Then the result field "withheld_fields" is "relationship"
    When the agent calls "find" with:
      """
      {"text": "tide", "sensitive": {"level": "private", "reason": "the owner asked about salaries"}}
      """
    Then "project/11" is among the results

  @bug:a2kay-t1dp.2
  Scenario Outline: Explicit discovery views respect the vault sensitivity setting
    Given a fresh vault served over MCP<setting>
    And a profile "Robin Vale" with:
      """
      {"id": "me", "fields": {"sensitivity": "private"}, "body": "Private harbor preferences."}
      """
    And an ask "Private harbor question?" with:
      """
      {"fields": {"asked_by": "test", "sensitivity": "private"}}
      """
    When the agent calls "intro" with:
      """
      {"view": "user"}
      """
    Then the result field "user.text" <profile_visibility>
    When the agent calls "intro" with:
      """
      {"view": "asks"}
      """
    Then the result field "asks.total" is "<questions>"
    When the agent calls "intro" with:
      """
      {}
      """
    Then the result field "user" is not set

    Examples:
      | setting              | profile_visibility | questions |
      |                      | is set             | 1         |
      | , with sensitivity on | is not set        | 0         |

  @bug:a2kay-ba8o.3
  Scenario Outline: A malformed sensitive argument is refused with its shape: both levels, and that reason is required
    Given a fresh vault served over MCP, with sensitivity on
    When the agent calls "<tool>" with:
      """
      <arguments>
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "private"
    And the refusal field "message" contains "restricted"
    And the refusal field "message" contains "reason is required"

    Examples:
      | tool | arguments                                                |
      | find | {"text": "tide", "sensitive": true}                      |
      | find | {"text": "tide", "sensitive": {"reason": "asked"}}       |
      | read | {"ref": "project/11", "sensitive": {"level": "private"}} |

  @bug:a2kay-ba8o.3
  Scenario: A malformed sensitive inside a batch refuses that item with the same shape
    Given a fresh vault served over MCP, with sensitivity on
    When the agent calls "read" with:
      """
      {"refs": [{"ref": "project/11", "sensitive": "private"}]}
      """
    Then the result field "results.0.code" is "invalid_argument"
    And the result field "results.0.message" contains "reason is required"
