@agent @spec:entity-crud @spec:entity-attachments
Feature: File a long text from a local file
  An agent that already holds a long text on disk (a written-up meeting, a brief) makes it an
  entity's body by naming the file, instead of retyping every word through the call, and checks
  by the hash the result returns that the body landed whole.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a local file "brief.md" containing:
      """
      ---
      recorder: a dictation app
      ---
      ## Scope
      Move the harbor cranes before the storm season.
      """

  Scenario: The agent creates a doc whose body is a local file, its front matter left out, and gets the body's hash
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Harbor brief", "id": "harbor-brief", "parent": "project/7", "body_file": {"local_file": "brief.md", "strip_front_matter": true}}
      """
    Then the result field "body_sha256" is "aaffdbdf5db644b33706f0672bc2d546b814b9583f83000dc444b5bb0d58adb8"
    And the entity "doc/harbor-brief" field "body" starts with "## Scope"
    And the entity "doc/harbor-brief" field "body" contains "Move the harbor cranes before the storm season."
    And the entity "doc/harbor-brief" field "body" does not contain "recorder"

  Scenario: Without strip_front_matter the body is the whole file, its front matter too
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Harbor brief", "id": "harbor-brief", "parent": "project/7", "body_file": {"local_file": "brief.md"}}
      """
    Then the result field "body_sha256" is set
    And the entity "doc/harbor-brief" field "body" contains "recorder: a dictation app"
    And the entity "doc/harbor-brief" field "body" contains "Move the harbor cranes before the storm season."

  Scenario: The agent names the body file as a plain path, on create and on update
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Harbor brief", "id": "harbor-brief", "parent": "project/7", "body_file": "brief.md"}
      """
    Then the entity "doc/harbor-brief" field "body" contains "recorder: a dictation app"
    When the agent calls "update" with:
      """
      {"ref": "project/7", "body_file": "brief.md"}
      """
    Then the entity "project/7" field "body" contains "Move the harbor cranes before the storm season."

  @bug:a2kay-ba8o.24
  Scenario: Each item of a batch create takes its own body file, and one that cannot be read refuses only itself
    Given a local file "host-keys.txt" outside the attach folders containing:
      """
      Host *
      """
    When the agent calls "create" with:
      """
      {
        "type": "doc", "parent": "project/7",
        "items": [
          {"title": "Harbor brief", "id": "harbor-brief", "body_file": {"local_file": "brief.md", "strip_front_matter": true}},
          {"title": "Plain brief", "id": "plain-brief", "body_file": "brief.md"},
          {"title": "Host notes", "id": "host-notes", "body_file": {"local_file": "host-keys.txt"}},
          {"title": "Typed brief", "id": "typed-brief", "body": "Typed.", "body_file": "brief.md"}
        ]
      }
      """
    Then the result field "results.0.body_sha256" is "aaffdbdf5db644b33706f0672bc2d546b814b9583f83000dc444b5bb0d58adb8"
    And the result field "results.1.ref" is "doc/plain-brief"
    And the result field "results.2.code" is "invalid_argument"
    And the result field "results.3.code" is "invalid_argument"
    And the entity "doc/harbor-brief" field "body" does not contain "recorder"
    And "doc/host-notes" does not exist

  Scenario: The tool list shows the body file object's shape, and a plain path beside it
    Then the tool list field "create.body_file.anyOf.0.properties.strip_front_matter.type" is "boolean"
    And the tool list field "update.body_file.anyOf.1.type" is "string"

  Scenario: The agent replaces an entity's body with a local file
    When the agent calls "update" with:
      """
      {"ref": "project/7", "body_file": {"local_file": "brief.md", "strip_front_matter": true}}
      """
    Then the result field "body_sha256" is "aaffdbdf5db644b33706f0672bc2d546b814b9583f83000dc444b5bb0d58adb8"
    And the entity "project/7" field "body" contains "Move the harbor cranes before the storm season."
    And the entity "project/7" field "body" does not contain "Move the harbor."

  Scenario: A body file sent with the version of a partial read is refused, as a whole body is
    Given a project "Pier extension" with id "12" and a long body:
      """
      ## Survey
      <filler 9000>

      ## Budget
      <filler 9000>
      """
    And the agent has read "project/12"
    When the agent calls "update" with:
      """
      {"ref": "project/12", "version": "$version_read", "body_file": {"local_file": "brief.md"}}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.argument" is "body_file"
    And the entity "project/12" field "body" does not contain "cranes"

  Scenario Outline: A body sent two ways at once is refused before anything is written
    When the agent calls "update" with:
      """
      {"ref": "project/7", "body_file": {"local_file": "brief.md"}, <other>}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.argument" is "body_file"
    And the entity "project/7" field "body" does not contain "cranes"

    Examples:
      | other                                                         |
      | "body": "Move the cranes."                                    |
      | "edits": [{"old_string": "Move", "new_string": "Lift"}]       |

  Scenario: A file outside the folders a file may be read from is refused and nothing is created
    Given a local file "host-keys.txt" outside the attach folders containing:
      """
      Host *
      """
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Host notes", "id": "host-notes", "parent": "project/7", "body_file": {"local_file": "host-keys.txt"}}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "attachment_path_not_allowed"
    And the refusal field "details.argument" is "body_file.local_file"
    And "doc/host-notes" does not exist

  Scenario: A binary file is refused as a body, with the attach to use instead
    Given a local file "survey.bin" of 1 MiB of random bytes
    When the agent calls "create" with:
      """
      {"type": "doc", "title": "Pier survey", "id": "pier-survey", "parent": "project/7", "body_file": {"local_file": "survey.bin"}}
      """
    Then the call is refused with "invalid_argument"
    And the refusal field "details.argument" is "body_file.local_file"
    And the refusal field "hint" contains "attach"
    And "doc/pier-survey" does not exist
