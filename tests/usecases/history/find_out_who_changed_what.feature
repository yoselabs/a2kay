@owner @git @spec:vault-history @spec:audit-log @spec:surface-reconciler
Feature: Find out who changed what
  The owner traces each change to an entity back to the verb, the client and the session that made it.

  Background:
    Given a fresh vault served over MCP, with its history in git
    And a project "Harbor migration" with id "7" and body:
      """
      ## Plan
      Move the harbor.
      """

  Scenario: Every change to an entity is a commit naming its verb, client and session
    When the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in May.\n"}
      """
    And the owner runs "git log --format=%s '--grep=^A2kay-Entity: kay://entity/project/7$'"
    Then the output contains "entity.update project/7"
    And the output contains "entity.create project/7"
    When the owner runs "git show -s --format=%(trailers:only,unfold) HEAD"
    Then the output contains "A2kay-Principal: mcp:"
    And the output contains "A2kay-Session: "
    When the owner runs "a2kay admin audit_log --verb entity.update"
    Then the output contains "mcp:"

  @bug:a2kay-p0h0.74
  Scenario: Writes from two MCP sessions leave commits that tell the sessions apart
    When the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in May.\n"}
      """
    And someone else calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in June.\n"}
      """
    Then the last 2 commits name different sessions

  @bug:a2kay-oub
  Scenario: A note named for secrets or tokens is still committed
    Given a capture "Secret handshake" with id "secret-handshake" and body:
      """
      The ops team greets Acme with a wave.
      """
    And a capture "Token budget" with id "token-budget" and body:
      """
      Two tokens per berth.
      """
    When the owner runs "git status --porcelain"
    Then the output is ""
    When the owner runs "a2kay admin history_status"
    Then the output field "pending.refused" has 0 items

  Scenario: A deletion is a commit of its own
    When the agent calls "delete" with:
      """
      {"ref": "project/7"}
      """
    And the owner runs "git log -1 --format=%s"
    Then the output contains "entity.delete project/7"

  Scenario: A write succeeds when git cannot commit, and waits uncommitted
    Given the owner puts the file ".git/index.lock" in the vault containing:
      """
      """
    When the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in May.\n"}
      """
    And the agent reads "project/7"
    Then the section text contains "Move the harbor in May."
    When the owner runs "a2kay admin history_status"
    Then the output contains "Projects/7/README.md"

  Scenario: Edits made in an editor are committed together as an outside edit
    Given a project "Pier extension" with id "12" and body:
      """
      ## Plan
      Drive new piles.
      """
    When the owner puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "7"
      ---
      ## Plan
      Dredge the channel first.
      """
    And the owner puts the file "Projects/12/README.md" in the vault containing:
      """
      ---
      title: Pier extension
      type: project
      id: "12"
      ---
      ## Plan
      Drive steel piles.
      """
    And the background file watcher runs once
    And the owner runs "git show --name-only --format=%s%n%(trailers:only,unfold) HEAD"
    Then the output contains "external edit"
    And the output contains "A2kay-Principal: fs"
    And the output contains "Projects/7/README.md"
    And the output contains "Projects/12/README.md"

  @bug:a2kay-mzfh
  Scenario: A change git refused while another program held its index is committed with the next change
    When the owner puts the file ".git/index.lock" in the vault containing:
      """
      held by another git
      """
    And the agent calls "update" with:
      """
      {"ref": "project/7", "body": "## Plan\nMove the harbor in May.\n"}
      """
    And the vault file ".git/index.lock" is deleted
    And the agent calls "create" with:
      """
      {"type": "project", "title": "Lighthouse", "id": "8"}
      """
    And the owner runs "git status --porcelain"
    Then the output is ""
    When the owner runs "git log -p --format=%s -2"
    Then the output contains "entity.update project/7"
    And the output contains "+Move the harbor in May."
    And the output contains "entity.create project/8"
