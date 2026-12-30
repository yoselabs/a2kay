@owner @spec:vault-history @spec:vault-sync @spec:serve-single-owner
Feature: Recover from a merge conflict or a crash
  The owner fixes a conflicting sync by hand and gets an unlocked vault; a crash leaves nothing uncommitted.

  Background:
    Given a fresh vault served over MCP, with its history in git
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And the vault's remote is shared with another machine
    And another machine puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "7"
      ---
      ## Plan
      Move the harbor in May.
      """
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in June.\n"}
      """

  Scenario: A conflict locks the vault until the owner fixes the file and syncs again
    When the owner runs "a2kay sync"
    Then the output field "state" is "conflict"
    And the output contains "Projects/7/README.md"
    When the agent reads "project/7"
    Then the call is refused with "vault_locked"
    And the refusal field "message" contains "a2kay sync"
    When the owner puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "7"
      ---
      ## Plan
      Move the harbor in May, finish in June.
      """
    And the owner runs "a2kay sync"
    Then the output field "state" is "ok"
    And the output field "merge" is "merged"
    And the remote has the latest local commit
    When the agent reads "project/7"
    Then the section text contains "Move the harbor in May, finish in June."

  @bug:a2kay-ba8o.39 @bug:a2kay-8mnq
  Scenario: While the vault is locked, intro counts affected files and names the way out
    When the owner runs "a2kay sync"
    And the agent calls "intro" with:
      """
      {}
      """
    Then the result field "health" contains "merge conflict"
    And the result field "health" contains "1 file"
    And the result field "health" contains "a2kay sync"
    And the result field "catalog" is not set
    When the agent calls "intro" with:
      """
      {"kinds": ["project"]}
      """
    Then the result field "health" contains "1 file"

  @bug:a2kay-8mnq
  Scenario Outline: Agent warnings count sensitive conflicts without naming them
    Given the owner puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "7"
      sensitivity: <level>
      ---
      Move the harbor in June.
      """
    When the background file watcher runs once
    And the owner runs "a2kay sync"
    And the agent calls "intro" with:
      """
      {}
      """
    Then the result does not contain "Projects/7"
    And the result field "health" contains "1 file"
    And the result field "health" contains "a2kay sync"
    When the agent reads "project/7"
    Then the call is refused with "vault_locked"
    And the refusal does not contain "Projects/7"
    And the refusal field "message" contains "1 file"

    Examples:
      | level      |
      | restricted |
      | private    |

  Scenario: A sync with a conflict marker still in the file changes nothing
    When the owner runs "a2kay sync"
    And the owner runs "a2kay sync"
    Then the output field "state" is "conflict"
    And the output contains "Projects/7/README.md"
    And the vault file "Projects/7/README.md" contains "<<<<<<<"

  Scenario: The lock survives a server restart
    When the owner runs "a2kay sync"
    And the server stops
    And the server starts
    And the agent reads "project/7"
    Then the call is refused with "vault_locked"

  Scenario: Aborting the merge with git releases the lock
    When the owner runs "a2kay sync"
    And the owner runs "git merge --abort"
    And the agent reads "project/7"
    Then the section text contains "Move the harbor in June."

  Scenario: The background sync never finishes a merge on its own
    When the owner runs "a2kay sync"
    And the owner puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "7"
      ---
      ## Plan
      Move the harbor in May, finish in June.
      """
    And the background sync runs once
    And the agent reads "project/7"
    Then the call is refused with "vault_locked"

  Scenario: Changes left uncommitted by a crash become one recovery commit at boot
    When the server stops
    And the owner puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "7"
      ---
      ## Plan
      Move the harbor in July.
      """
    And the server starts
    And the owner runs "git log -1 --format=%s"
    Then the output contains "recovered: uncommitted changes found at startup"
    When the owner runs "git status --porcelain"
    Then the output is ""

  Scenario: A CLI write goes through the server that owns the vault, and a CLI read works
    When the owner runs "a2kay entity create --type project --id 8 --title Lighthouse --body 'The lighthouse.'"
    Then the exit code is "0"
    When the owner runs "a2kay admin locate --ref project/8"
    Then the output contains "Projects/"

  @slow @bug:a2kay-esqi.3
  Scenario Outline: Record sync recovers an untouched conflict left by the old merge
    Real Git merges between two repositories and a restarted MCP server are the behavior under test.
    When the owner runs "a2kay sync"
    Then the output field "state" is "conflict"
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    When <sync>
    And the agent reads "project/7"
    Then the result field "ref" is "project/7"
    When the owner runs "git status --porcelain"
    Then the output is ""

    Examples:
      | sync                          |
      | the owner runs "a2kay sync"    |
      | the background sync runs once |

  @bug:a2kay-esqi.3
  Scenario: Record sync keeps a hand edited old conflict locked
    When the owner runs "a2kay sync"
    Given the owner sets "A2KAY_SYNC_MERGE" to "records" in the environment
    When the owner puts the file "Projects/7/README.md" in the vault containing:
      """
      A person started resolving this file.
      """
    And the owner runs "a2kay sync"
    Then the output field "state" is "conflict"
    When the agent reads "project/7"
    Then the call is refused with "vault_locked"
    And the refusal field "message" contains "the owner can run"
    And the vault file "Projects/7/README.md" contains "A person started resolving this file."
