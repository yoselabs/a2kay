@owner @spec:vault-layout @spec:store-lifecycle @spec:vault-trust @spec:vault-search @spec:graph-index @spec:vault-sync
Feature: Restore after losing state
  The vault's files and their git history are the truth; everything in the config home is
  derived or can be granted again (ADR 0066, ADR 0073): the search and graph indexes, the embed
  cache, the job trust, the history status and the audit log. Losing it costs
  time and a few acts of the owner, never the vault. Restoring an older copy of the vault under a
  newer index is caught up by the start, and the history sync never rewrites the remote.

  Scenario: A lost config home is rebuilt from the vault and the vault does not change
    Given a vault with no jobs
    And the owner puts the file ".a2kay/jobs/stamp.py" in the vault containing:
      """
      __a2kay_job__ = {"name": "stamp", "schedule": "1h", "timeout_seconds": 60}

      def run(ctx):
          return {"stamped": True}
      """
    And the owner runs "a2kay entity create --type project --id 8 --title 'Dock repair' --body 'Fix the pier.'"
    And the owner runs "a2kay entity create --type project --id 7 --title 'Harbor migration' --body 'Needs [[project/8]]. Tide tables are wrong.'"
    And the owner runs "git add -A"
    And the owner runs "git commit -qm 'the stamp job'"
    And the owner runs "a2kay admin trust_vault"
    And the owner runs "a2kay admin run_job --name stamp"
    And the vault's files and commit are noted
    When the config home is deleted
    And the vault is served over HTTP from this process
    And the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the output field "stage" is "ready"
    And the output field "search.coverage.embedded" is "0"
    When the owner runs "a2kay find --text 'tide tables'"
    Then the output contains "project/7"
    And the output field "semantic" is "off"
    When the owner runs "a2kay graph backlinks --type project --id 8"
    Then the output contains "project/7"
    When the owner runs "a2kay admin run_job --name stamp"
    Then the exit code is "77"
    And the output contains "trust_required"
    And the output contains "review the jobs, then run `a2kay admin trust_vault`"
    And the vault's files and commit are as they were noted
    When the owner runs "git status --porcelain"
    Then the output is ""

  Scenario: An older copy of the vault under a newer index is caught up at the start, not served stale
    Given a fresh vault served over MCP, with its history in git
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And the vault is copied aside
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in June.\n"}
      """
    And a project "Dock lights" with id "10" and body:
      """
      ## Plan
      Needs [[project/7]]. Wire the dock.
      """
    When the agent finds "wire the dock"
    Then the first result is "project/10"
    When the vault is replaced by the copy made aside
    And the server starts
    And the agent finds "June"
    Then nothing is found
    When the agent finds "harbor"
    Then the first result is "project/7"
    When the agent reads the first result
    Then the section text contains "Move the harbor."
    And the section text does not contain "June"
    When the agent finds "wire the dock"
    Then nothing is found
    When the owner runs "a2kay graph backlinks --type project --id 7"
    Then the output does not contain "project/10"
    When the owner runs "a2kay doctor"
    Then the exit code is "0"

  # Process boundary: real git: clone, push and pull between a vault and its bare remote are separate git processes, not recorded commits (5 s alone)
  @real_git
  Scenario: Whatever the remote holds beyond an older copy is brought back by the start's own sync
    Given a fresh vault served over MCP, with its history in git
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And the vault's remote is shared with another machine
    And the vault is copied aside
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in June.\n"}
      """
    And a project "Dock lights" with id "10" and body:
      """
      ## Plan
      Needs [[project/7]]. Wire the dock.
      """
    And the owner runs "a2kay sync"
    When the vault is replaced by the copy made aside
    And the server starts
    And the background sync runs once
    And the agent finds "wire the dock"
    Then the first result is "project/10"
    When the agent finds "June"
    Then the first result is "project/7"
    And the remote has the latest local commit

  # Process boundary: real git: clone, push and pull between a vault and its bare remote are separate git processes, not recorded commits (5 s alone)
  @real_git
  Scenario: Work done on an older copy that the remote has moved past is a conflict to resolve, never a force push
    Given a fresh vault served over MCP, with its history in git
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And the vault's remote is shared with another machine
    And the vault is copied aside
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in June.\n"}
      """
    And the owner runs "a2kay sync"
    When the vault is replaced by the copy made aside
    And the server starts
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in July.\n"}
      """
    And the owner runs "a2kay sync"
    Then the output field "state" is "conflict"
    And the output contains "Projects/7/README.md"
    And the remote lacks the latest local commit
    When the agent reads "project/7"
    Then the call is refused with "vault_locked"
    And the refusal field "message" contains "a2kay sync"

  # Process boundary: real git: clone, push and pull between a vault and its bare remote are separate git processes, not recorded commits (5 s alone)
  @real_git
  Scenario: Older files copied over a newer git history are committed as a new change on top, and the history keeps what they replaced
    Given a fresh vault served over MCP, with its history in git
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And the vault's remote is shared with another machine
    And the vault is copied aside
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in June.\n"}
      """
    And the owner runs "a2kay sync"
    When the vault's files, not its git history, are replaced by the copy made aside
    And the server starts
    And the agent finds "June"
    Then nothing is found
    When the owner runs "git log --oneline"
    Then the output contains "recovered: uncommitted changes found at startup"
    And the output contains "entity.update project/7"
    When the owner runs "a2kay sync"
    Then the output field "state" is "ok"
    And the remote has the latest local commit

  Scenario: A lost config home does not stop the history sync, which starts its status over
    Given a fresh vault served over MCP, with its history in git
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """
    And the vault's remote is shared with another machine
    And the vault's files and commit are noted
    When the config home is deleted
    And the server starts
    And the owner runs "a2kay sync"
    Then the output field "state" is "ok"
    And the vault's files and commit are as they were noted
    When the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in June.\n"}
      """
    And the owner runs "a2kay sync"
    Then the output field "state" is "ok"
    And the remote has the latest local commit
