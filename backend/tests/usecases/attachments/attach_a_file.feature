@agent @spec:entity-attachments @spec:optimistic-concurrency
Feature: Attach a file
  An agent keeps a local file with the entity it belongs to, then reads it back later.

  Background:
    Given a fresh vault served over MCP
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And a local file "minutes.txt" containing:
      """
      Decided to ship on Friday.
      Owner: the ops team.
      """

  Scenario: The agent attaches a file and reads it back as text
    When the agent attaches "minutes.txt" to "project/7"
    Then "project/7" has attachment "minutes.txt" of type "text/plain"
    When the agent reads attachment "minutes.txt" of "project/7" as text
    Then the text is:
      """
      Decided to ship on Friday.
      Owner: the ops team.
      """

  Scenario: Attaching the same name twice keeps one attachment with the new content
    When the agent attaches "minutes.txt" to "project/7"
    And the local file "minutes.txt" now contains:
      """
      Moved to Monday.
      """
    And the agent attaches "minutes.txt" to "project/7"
    Then "project/7" has 1 attachment
    When the agent reads attachment "minutes.txt" of "project/7" as text
    Then the text is:
      """
      Moved to Monday.
      """

  Scenario: An attach based on a stale read is refused with the current entity
    Given the agent has read "project/7"
    And someone else retitles "project/7" to "Harbor move"
    When the agent attaches "minutes.txt" to "project/7" with the version it read
    Then the call is refused with "version_conflict"
    And the refusal carries the current title "Harbor move"
    And "project/7" has 0 attachments

  Scenario: A file outside the folders the agent may attach from is refused and nothing is attached
    Given a local file "host-keys.txt" outside the attach folders containing:
      """
      Host *
      """
    And the agent has read "project/7"
    When the agent attaches "host-keys.txt" to "project/7" with the version it read
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "attachment_path_not_allowed"
    And "project/7" has 0 attachments

  @bug:a2kay-mfzm
  Scenario: A file in the agent's own scratchpad is attached with no copy step
    Given a local file "screen.txt" in an agent scratchpad containing:
      """
      Error banner: quota exceeded.
      """
    When the agent attaches "screen.txt" to "project/7"
    Then "project/7" has attachment "screen.txt" of type "text/plain"

  @bug:a2kay-mfzm
  Scenario: A file in the agent's scratchpad is also read as the body of a note
    Given a local file "brief.md" in an agent scratchpad containing:
      """
      Scratch notes.
      """
    When the agent calls "update" with:
      """
      {"ref": "project/7", "body_file": "brief.md"}
      """
    Then the entity "project/7" field "body" contains "Scratch notes."

  @bug:a2kay-ba8o.40
  Scenario: A file in a Codex worktree is attached and read as a body, with no copy step
    Given a local file "codex-notes.txt" in a Codex worktree containing:
      """
      Notes from a Codex task.
      """
    When the agent attaches "codex-notes.txt" to "project/7"
    Then "project/7" has attachment "codex-notes.txt" of type "text/plain"
    When the agent calls "update" with:
      """
      {"ref": "project/7", "body_file": "codex-notes.txt"}
      """
    Then the entity "project/7" field "body" contains "Notes from a Codex task."

  @bug:a2kay-ba8o.40
  Scenario Outline: A file under ~/.ssh, in Codex's own folders outside its worktrees, or in no allowed folder is refused, naming the folders allowed
    Given a local file "<name>" <where> containing:
      """
      Host *
      """
    And the agent has read "project/7"
    When the agent attaches "<name>" to "project/7" with the version it read
    Then the call is refused with "invalid_argument"
    And the refusal field "message" contains "attachment_path_not_allowed"
    And the refusal field "message" contains ".codex/worktrees"
    And the refusal field "message" contains "scratchpad"
    And "project/7" has 0 attachments

    Examples:
      | name       | where                                          |
      | config     | in the home folder's .ssh                      |
      | notes.txt  | in the Codex folder outside its worktrees      |
      | stray.txt  | outside the attach folders                     |

  Scenario: A .jsonl transcript attaches as newline-delimited JSON and reads back as text
    Given a local file "standup.jsonl" containing:
      """
      {"speaker": "the ops team", "said": "Ship on Friday."}
      {"speaker": "Acme", "said": "Agreed."}
      """
    When the agent attaches "standup.jsonl" to "project/7"
    Then "project/7" has attachment "standup.jsonl" of type "application/x-ndjson"
    When the agent reads attachment "standup.jsonl" of "project/7" as text
    Then the text is:
      """
      {"speaker": "the ops team", "said": "Ship on Friday."}
      {"speaker": "Acme", "said": "Agreed."}
      """

  Scenario Outline: A 3D scan attaches under its declared model type
    Given a local file "<name>" containing:
      """
      mesh bytes
      """
    When the agent calls "create" with:
      """
      {"type": "project", "title": "Pier survey", "id": "13", "attach": {"local_file": "<name>", "media_type": "<type>"}, "body": "Notes on Pier survey.\n"}
      """
    Then "project/13" has attachment "<name>" of type "<type>"

    Examples:
      | name      | type                |
      | scan.usdz | model/vnd.usdz+zip  |
      | scan.glb  | model/gltf-binary   |

  Scenario: The agent attaches a file in the same call that creates the entity
    When the agent calls "create" with:
      """
      {"type": "project", "title": "Pier extension", "id": "12", "attach": {"local_file": "minutes.txt"}, "body": "Notes on Pier extension.\n"}
      """
    Then "project/12" has attachment "minutes.txt" of type "text/plain"
    And "project/12" has 1 attachment

  Scenario: The agent names the file as a plain path, on create and on update
    When the agent calls "create" with:
      """
      {"type": "project", "title": "Pier extension", "id": "12", "attach": "minutes.txt", "body": "Notes on Pier extension.\n"}
      """
    Then "project/12" has attachment "minutes.txt" of type "text/plain"
    When the agent calls "update" with:
      """
      {"ref": "project/7", "attach": "minutes.txt"}
      """
    Then "project/7" has attachment "minutes.txt" of type "text/plain"

  Scenario: The tool list shows the attach object's shape, and a plain path beside it
    Then the tool list field "create.attach.anyOf.0.properties.local_file.type" is "string"
    And the tool list field "update.attach.anyOf.1.type" is "string"

  # secret-names: one list for every file, naming secret files rather than secret words. A
  # name that only mentions one commits like any other (the history check after the scenario
  # fails it if anything was left out); a secret file's name is refused before anything is written.
  @bug:a2kay-npdx
  Scenario: A file whose name only mentions a token is attached and kept in history
    Given a local file "meeting-token-notes.txt" containing:
      """
      Token budget for the harbor model: settled.
      """
    When the agent attaches "meeting-token-notes.txt" to "project/7"
    Then "project/7" has attachment "meeting-token-notes.txt" of type "text/plain"

  @bug:a2kay-npdx
  Scenario: Attaching a file named like a secret file is refused and nothing is written
    Given a local file ".env" containing:
      """
      SAMPLE_SETTING=placeholder
      """
    When the agent calls "update" with:
      """
      {"ref": "project/7", "attach": {"local_file": ".env"}}
      """
    Then the call is refused with "secret_file_name"
    And the refusal field "details.pattern" is ".env"
    And the refusal field "details.argument" is "attach.name"
    And the refusal field "message" contains "rename"
    And "project/7" has 0 attachments
    And the vault holds no "**/.env"

  @bug:a2kay-npdx
  Scenario: Creating an entity with a private key attached is refused and creates nothing
    Given a local file "id_rsa" containing:
      """
      not a real key
      """
    When the agent calls "create" with:
      """
      {"type": "project", "title": "Pier extension", "id": "12", "attach": {"local_file": "id_rsa"}, "body": "Notes on Pier extension.\n"}
      """
    Then the call is refused with "secret_file_name"
    And the refusal field "details.pattern" is "id_rsa"
    And "project/12" does not exist
    And the vault holds no "**/id_rsa"
