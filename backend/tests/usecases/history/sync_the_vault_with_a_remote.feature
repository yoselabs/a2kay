@owner @spec:vault-history @spec:vault-sync
Feature: Sync the vault with a remote
  The owner keeps one vault on two machines: work from the other machine arrives, local work is pushed soon after.

  Background:
    Given a fresh vault served over MCP, with its history in git
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And the vault's remote is shared with another machine

  @bug:a2kay-esqi.3
  Scenario Outline: A timed out record merge reports the command and releases the vault for a retry
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    And another machine puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Published harbor plan
      type: project
      id: "7"
      ---
      ## Plan
      Move the harbor.
      """
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nLocal plan.\n"}
      """
    And the record merge git command times out once
    When the owner runs "<command>"
    Then the output field "state" is "blocked"
    And the output field "last_error" contains "git merge-tree timed out"
    And the vault holds no ".git/MERGE_HEAD"
    And the vault holds no ".git/index.lock"
    And the vault file "Projects/7/README.md" contains "Local plan."
    When the owner runs "<command>"
    Then the output field "state" is "ok"
    And the entity "project/7" field "title" is "Published harbor plan"
    When the agent reads "project/7"
    Then the section text contains "Local plan."

    Examples:
      | command          |
      | a2kay sync       |
      | a2kay admin sync |

  @bug:a2kay-i4ql
  Scenario Outline: A busy startup fetch catches up while the server answers requests
    Given the owner sets "A2KAY_SYNC_MERGE" to "<mode>" in the environment
    And another machine puts the file "Projects/12/README.md" in the vault containing:
      """
      ---
      title: Pier extension
      type: project
      id: "12"
      ---
      ## Plan
      Drive new piles.
      """
    And the startup history fetch takes 20 seconds
    When the agent reads "project/7"
    Then the section text contains "Move the harbor."
    When the startup history fetch finishes
    And the owner runs "a2kay admin history_status"
    Then the output field "history.state" is "ok"
    When the agent reads "project/12"
    Then the section text contains "Drive new piles."

    Examples:
      | mode    |
      | off     |
      | records |

  @bug:a2kay-2ki7
  Scenario Outline: Owner sync packs accumulated loose objects with record merging disabled
    Given the owner sets "A2KAY_SYNC_MERGE" to "off" in the environment
    And the vault has 2400 extra loose git objects
    When the owner runs "<command>"
    Then the output field "state" is "ok"
    And the vault has packed its loose objects and every original object is readable

    Examples:
      | command          |
      | a2kay sync       |
      | a2kay admin sync |

  @bug:a2kay-2ki7
  Scenario Outline: The served <path> packs accumulated loose objects
    Given the owner sets "A2KAY_SYNC_MERGE" to "off" in the environment
    And the vault has 2400 extra loose git objects
    And a project "Dock lighting" with id "15" and body:
      """
      ## Plan
      Light the dock.
      """
    When the background push runs <after> seconds after the last commit
    Then the remote has the latest local commit
    And the vault has packed its loose objects and every original object is readable

    Examples:
      | path          | after |
      | delayed push  | 31    |
      | periodic sync | 661   |

  Scenario: Work from the other machine fast-forwards and can be found
    Given another machine puts the file "Projects/12/README.md" in the vault containing:
      """
      ---
      title: Pier extension
      type: project
      id: "12"
      ---
      ## Plan
      Drive new piles.
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "ok"
    And the output field "merge" is "fast_forward"
    When the agent finds "piles"
    Then the first result is "project/12"

  @bug:a2kay-ba8o.39
  Scenario: Two machines editing different entities converge with no lock
    Given another machine puts the file "Projects/12/README.md" in the vault containing:
      """
      ---
      title: Pier extension
      type: project
      id: "12"
      ---
      ## Plan
      Drive new piles.
      """
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in June.\n"}
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "ok"
    And the output field "merge" is "merged"
    When the agent calls "intro" with:
      """
      {}
      """
    Then the result field "health" is not set
    When the agent reads "project/12"
    Then the section text contains "Drive new piles."

  @bug:a2kay-k9e7
  Scenario Outline: Record sync merges divergent commits through symlinked paths
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    And sync uses symlinked "<place>" paths
    And another machine puts the file "Projects/12/README.md" in the vault containing:
      """
      ---
      title: Pier extension
      type: project
      id: "12"
      ---
      ## Plan
      Drive new piles.
      """
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in June.\n"}
      """
    When the owner runs "<command>"
    Then the output field "state" is "ok"
    And the output field "merge" is "merged"
    When the agent reads "project/12"
    Then the section text contains "Drive new piles."
    When the agent reads "project/7"
    Then the section text contains "Move the harbor in June."

    Examples:
      | place               | command          |
      | temporary           | a2kay sync       |
      | temporary           | a2kay admin sync |
      | vault               | a2kay sync       |
      | vault               | a2kay admin sync |
      | temporary and vault | a2kay sync       |
      | temporary and vault | a2kay admin sync |

  Scenario: A local commit is pushed about 30 seconds after it was made
    Given a project "Dock lighting" with id "15" and body:
      """
      ## Plan
      Light the dock.
      """
    When the background push runs 10 seconds after the last commit
    Then the remote lacks the latest local commit
    When the background push runs 31 seconds after the last commit
    Then the remote has the latest local commit

  @spec:no-duplicate-entities
  Scenario: A pull that brings a copy of a local entity keeps the published one and moves the links to it
    Given a doc "Harbor notes" with:
      """
      {"id": "harbor-notes", "body": "See [[project/7]].\n"}
      """
    And another machine puts the file "Projects/12/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "12"
      ---
      ## Plan
      Move the harbor.
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "ok"
    And "project/7" does not exist
    And the entity "project/12" field "title" is "Harbor migration"
    When the agent reads section "*" of "doc/harbor-notes"
    Then the section text contains "See [[project/12]]."

  @spec:no-duplicate-entities
  Scenario: A pull that brings a near-match files an ask and removes nothing
    Given another machine puts the file "Projects/12/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "12"
      ---
      ## Plan
      Move the harbor in June instead.
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "ok"
    And the entity "project/7" field "title" is "Harbor migration"
    And the entity "project/12" field "title" is "Harbor migration"
    When the agent calls "find" with:
      """
      {"type": "ask"}
      """
    Then the results are "ask/1"
    When the agent reads "ask/1"
    Then the section text contains "project/7"
    And the section text contains "project/12"

  Scenario: A push the remote rejects waits for a sync, which merges and pushes
    Given another machine puts the file "Projects/12/README.md" in the vault containing:
      """
      ---
      title: Pier extension
      type: project
      id: "12"
      ---
      ## Plan
      Drive new piles.
      """
    And a project "Dock lighting" with id "15" and body:
      """
      ## Plan
      Light the dock.
      """
    When the background push runs 31 seconds after the last commit
    And the owner runs "a2kay admin history_status"
    Then the output field "history.state" is "pending"
    And the output field "history.failure_count" is "1"
    And the output field "history.failures.0.state" is "rejected"
    When the owner runs "a2kay sync"
    Then the output field "merge" is "merged"
    And the output field "pushed" is "true"
    And the remote has the latest local commit

  Scenario: A vault with no upstream commits locally and says so
    Given the vault's remote is removed
    And a project "Dock lighting" with id "15" and body:
      """
      ## Plan
      Light the dock.
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "no_remote"
    When the owner runs "git log -1 --format=%s"
    Then the output contains "entity.create project/15"

  Scenario: With sync turned off the remote is never contacted
    Given the vault's remote is turned off
    And a project "Dock lighting" with id "15" and body:
      """
      ## Plan
      Light the dock.
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "off"
    And the remote lacks the latest local commit

  @bug:a2kay-02xn
  Scenario: A short outage stays quiet and one over a day raises an alert
    Given the vault's remote is unreachable
    And a project "Dock lighting" with id "15" and body:
      """
      ## Plan
      Light the dock.
      """
    When the background push runs after failing for 2 hours
    And the owner runs "a2kay admin history_status"
    Then the output field "history.state" is "offline"
    And the output field "history.alerts" does not contain "offline>24h"
    When the background push runs after failing for 25 hours
    And the owner runs "a2kay admin history_status"
    Then the output field "history.alerts" contains "offline>24h"

  Scenario: A merge that would overwrite a local file is blocked and changes nothing
    Given another machine puts the file "drafts/berths.txt" in the vault containing:
      """
      theirs
      """
    And the owner puts the file "drafts/berths.txt" in the vault containing:
      """
      mine
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "blocked"
    When the owner runs "a2kay admin history_status"
    Then the output field "history.failure_count" is "1"
    And the output field "history.failures.0.state" is "blocked"
    And the vault file "drafts/berths.txt" contains "mine"

  Scenario: An agent cannot sync or read history over MCP
    Then the tool list field "sync" is not set
    And the tool list field "history_status" is not set
    And the tool list field "history_push" is not set

  @spec:vault-format
  Scenario: A pull that brings a newer vault format is stopped before anything is written, with an alert
    Given another machine puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 99
      """
    And another machine puts the file "Projects/12/README.md" in the vault containing:
      """
      ---
      title: Pier extension
      type: project
      id: "12"
      ---
      ## Plan
      Drive new piles.
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "format"
    And the output field "last_error" contains "written by a newer a2kay"
    And the vault file ".a2kay/vault-format.yml" contains "format: 15"
    And the vault holds no "Projects/12/README.md"
    When the owner runs "a2kay admin history_status"
    Then the output field "history.state" is "format"
    And the output field "history.failure_count" is "1"
    And the output field "history.failures.0.state" is "format"
    And the output field "history.alerts" contains "update a2kay and restart"

  @spec:no-duplicate-entities
  Scenario: While the sync is stopped every tool result says not to write until a person has resolved it
    Given another machine puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 99
      """
    And another machine puts the file "Projects/12/README.md" in the vault containing:
      """
      ---
      title: Pier extension
      type: project
      id: "12"
      ---
      ## Plan
      Drive new piles.
      """
    When the owner runs "a2kay sync"
    And the agent reads "project/7"
    Then the result field "notices" contains "Do not write or update"
    And the result field "notices" contains "update a2kay and restart"
    When the agent finds "harbor"
    Then the result field "notices" contains "Do not write or update"

  @spec:vault-format
  Scenario: A pull in the same format is merged as before
    Given another machine puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 15
      # written on the other machine
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "ok"
    And the output field "merge" is "fast_forward"

  @bug:a2kay-esqi.3
  Scenario: Record sync keeps independent fields even when both clones changed one record
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    And another machine puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      # Keep this explanation with the title.
      title: 'Published harbor plan' # published spelling
      type: project
      id: "7"
      ---
      ## Plan
      Move the harbor.
      """
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in June.\n"}
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "ok"
    And the output field "merge" is "merged"
    And the entity "project/7" field "title" is "Published harbor plan"
    And the vault file "Projects/7/README.md" contains "# Keep this explanation with the title."
    And the vault file "Projects/7/README.md" contains "title: 'Published harbor plan' # published spelling"
    When the agent reads "project/7"
    Then the section text contains "Move the harbor in June."

  @bug:a2kay-esqi.3
  Scenario: Record sync asks about the body that loses a clash
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    And the owner sets "GIT_AUTHOR_DATE" to "2026-12-29T12:00:00Z" in the environment
    And another machine puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "7"
      ---
      ## Plan
      Published plan.
      """
    And the owner sets "GIT_AUTHOR_DATE" to "2026-12-29T10:00:00Z" in the environment
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nLocal plan.\n"}
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "ok"
    And the output field "merge" is "merged"
    When the agent calls "find" with:
      """
      {"type": "ask", "where": {"asked_by": "sync-merge"}}
      """
    Then the results are "ask/1"
    When the agent reads "ask/1"
    Then the result field "fields.payload.path" is "Projects/7/README.md"
    And the result field "fields.payload.field" is "body"
    And the result field "fields.payload.side" is "late"
    And the result field "fields.payload.content" is set
    And the sync ask holds the dropped text "## Plan"
    And the sync ask holds the dropped text "Local plan."

  @bug:a2kay-esqi.3
  Scenario: Record sync renumbers an independently created local project before merging
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    And another machine puts the file ".a2kay/ontology/project.yml" in the vault containing:
      """
      name: project
      id: {type: number}
      file_pattern: Projects/{id}/README.md
      when_to_use: A numbered undertaking
      shape: container
      body: expected
      fields:
        - {name: title, type: string, required: true}
      """
    And the owner runs "a2kay sync"
    And another machine puts the file "Projects/8/README.md" in the vault containing:
      """
      ---
      title: Published pier
      type: project
      id: "8"
      ---
      ## Plan
      Drive piles.
      """
    And a project "Local lighting" with id "8" and body:
      """
      ## Plan
      Light the pier.
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "ok"
    And the entity "project/8" field "title" is "Published pier"
    And the entity "project/9" field "title" is "Local lighting"

  @bug:a2kay-o9go
  Scenario Outline: Record sync follows a moved container and keeps the other machine's edit
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    And another machine runs git "mv Projects/7 Projects/007"
    And another machine runs git "commit -qm move"
    And another machine runs git "push -q"
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nLocal plan after the move.\n"}
      """
    When the owner runs "<command>"
    Then the output field "state" is "ok"
    And the vault holds no "Projects/7/README.md"
    And the vault file "Projects/007/README.md" contains "Local plan after the move."
    When the agent reads "project/7"
    Then the section text contains "Local plan after the move."

    Examples:
      | command          |
      | a2kay sync       |
      | a2kay admin sync |

  @bug:a2kay-esqi.3
  Scenario Outline: A clashing plain file becomes a question while other records sync
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    And another machine puts the file "instructions.txt" in the vault containing:
      """
      Original instructions
      """
    And the owner runs "a2kay sync"
    And another machine puts the file "instructions.txt" in the vault containing:
      """
      Published instructions
      """
    And another machine puts the file "Projects/12/README.md" in the vault containing:
      """
      ---
      type: project
      id: "12"
      title: Published pier
      ---
      ## Plan
      Drive piles.
      """
    And the owner puts the file "instructions.txt" in the vault containing:
      """
      Complete local instructions
      Keep this second line too.
      """
    And the owner runs "git add instructions.txt"
    And the owner runs "git commit -qm 'Local instructions'"
    And a project "Local lighting" with id "15" and body:
      """
      ## Plan
      Light the pier.
      """
    When the owner runs "<command>"
    Then the output field "state" is "ok"
    And the vault file "instructions.txt" contains "Published instructions"
    And the entity "project/12" field "title" is "Published pier"
    And the entity "project/15" field "title" is "Local lighting"
    When the agent reads "ask/1"
    Then the sync ask holds the dropped text "Complete local instructions"
    And the sync ask holds the dropped text "Keep this second line too."

    Examples:
      | command          |
      | a2kay sync       |
      | a2kay admin sync |

  @bug:a2kay-esqi.3
  Scenario: With record sync off a body clash still leaves the original merge lock
    Given the owner sets "A2KAY_SYNC_MERGE" to "off" in the environment
    And another machine puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "7"
      ---
      ## Plan
      Published plan.
      """
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nLocal plan.\n"}
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "conflict"
    When the owner runs "a2kay admin history_status"
    Then the output field "history.failure_count" is "1"
    When the owner runs "a2kay sync"
    And the owner runs "a2kay admin history_status"
    Then the output field "history.failure_count" is "1"
    And the vault file "Projects/7/README.md" contains "<<<<<<<"
    When the agent calls "intro" with:
      """
      {"view": "stats"}
      """
    Then the result field "warnings.0.subject" is "sync"
    And the result field "warnings.0.message" contains "1 file(s) affected"
    And the result field "warnings.0.message" contains "since"
    When the owner runs "a2kay doctor"
    Then the output contains "changes waiting to sync"
    And the output contains "a2kay sync"

  @bug:a2kay-esqi.7
  Scenario Outline: Standalone sync refuses to bypass the server's record merge setting
    Given the owner sets "A2KAY_SYNC_MERGE" to "off" in the environment
    And the owner puts the file ".git/a2kay-sync-merge" in the vault containing:
      """
      records
      """
    When the owner runs "<command>"
    Then the output field "state" is "blocked"
    And the output field "hint" contains "A2KAY_SYNC_MERGE=records"
    And the output field "last_error" contains "start the server"

    Examples:
      | command          |
      | a2kay sync       |
      | a2kay admin sync |

  @bug:a2kay-esqi.3
  Scenario: Record sync leaves settings on both sides for the owner without starting a git merge
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    And another machine puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 15
      # published settings
      """
    And the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      # local settings
      format: 15
      """
    When the owner runs "a2kay sync"
    Then the output field "state" is "conflict"
    And the vault file ".a2kay/vault-format.yml" contains "local settings"
    And the vault holds no ".git/MERGE_HEAD"

  @bug:a2kay-esqi.3
  Scenario Outline: Record sync asks about attachment metadata whose bytes would be missing
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    And another machine puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Published harbor plan
      type: project
      id: "7"
      ---
      ## Plan
      Move the harbor.
      """
    And the owner puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "7"
      attachments:
        - name: chart.txt
          media_type: text/plain
          role: source
          size: 5
          sha256: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
      ---
      ## Plan
      Move the harbor.
      """
    When the owner runs "<command>"
    Then the output field "state" is "ok"
    And the vault file "Projects/7/README.md" contains "title: Published harbor plan"
    And the vault holds no ".git/MERGE_HEAD"
    When the agent reads "ask/1"
    Then the sync ask holds the dropped text "title: Harbor migration"
    And the sync ask holds the dropped text "name: chart.txt"

    Examples:
      | command          |
      | a2kay sync       |
      | a2kay admin sync |
