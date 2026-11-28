@owner @spec:vault-layout
Feature: Roll back after migrating a vault
  `a2kay migrate` is one way: an older a2kay refuses a vault in a newer format. So a vault under
  version control gets a named point to go back to, and the run does not start on top of unsaved work.

  Background:
    Given a vault with no jobs

  Scenario: Migrate tags the vault before it changes its format, so a rollback has a named point
    Given the vault file ".a2kay/vault-format.yml" is deleted
    And the owner runs "git add -A"
    And the owner runs "git -c user.name=Robin -c user.email=robin@example.test commit -qm unstamped"
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "tagged the vault's state before migrating: a2kay/pre-migrate-format-none-"
    When the owner runs "git tag --list"
    Then the output contains "a2kay/pre-migrate-format-none-"
    And the vault file ".a2kay/vault-format.yml" contains "format:"

  Scenario: Migrate on a current vault tags nothing
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    When the owner runs "git tag --list"
    Then the output does not contain "pre-migrate"

  Scenario: Migrate refuses a vault with uncommitted changes, and --allow-dirty finishes an interrupted run
    Given the vault file ".a2kay/vault-format.yml" is deleted
    When the owner runs "a2kay migrate"
    Then the exit code is "1"
    And the output contains "uncommitted"
    And the output contains "--allow-dirty"
    And the vault holds no ".a2kay/vault-format.yml"
    When the owner runs "a2kay migrate --allow-dirty"
    Then the exit code is "0"
    And the vault holds ".a2kay/vault-format.yml"

  @bug:a2kay-6x01.26
  Scenario: Migrate commits what it changed as one commit naming the format, and a dry run commits nothing
    Given the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 8
      """
    And the owner runs "git add -A"
    And the owner runs "git -c user.name=Robin -c user.email=robin@example.test commit -qm older"
    And the vault's files and commit are noted
    When the owner runs "a2kay migrate --dry-run"
    Then the vault's files and commit are as they were noted
    When the owner runs "a2kay migrate"
    Then the exit code is "0"
    And the output contains "committed 1 file(s) as"
    And the output contains "a2kay migrate: vault format 8 -> 15"
    When the owner runs "git log --format=%s"
    Then the output contains "a2kay migrate: vault format 8 -> 15"
    When the owner runs "git rev-list --count HEAD"
    Then the output contains "3"
    When the owner runs "git status --porcelain"
    Then the output is ""
    Given the vault's files and commit are noted
    When the owner runs "a2kay migrate"
    Then the vault's files and commit are as they were noted

  @bug:a2kay-6x01.26
  Scenario: Migrate leaves its changes uncommitted over a vault that already had unrelated uncommitted changes
    Given the owner puts the file ".a2kay/vault-format.yml" in the vault containing:
      """
      format: 8
      """
    And the owner runs "git add -A"
    And the owner runs "git -c user.name=Robin -c user.email=robin@example.test commit -qm older"
    And the owner puts the file "Inbox/scratch.md" in the vault containing:
      """
      My own unsaved note.
      """
    When the owner runs "a2kay migrate --allow-dirty"
    Then the exit code is "0"
    And the output contains "left uncommitted"
    When the owner runs "git log --format=%s"
    Then the output does not contain "a2kay migrate"
    When the owner runs "git status --porcelain"
    Then the output contains "Inbox/"
