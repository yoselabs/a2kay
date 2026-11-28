@owner @spec:serve-single-owner @spec:vault-sync @spec:vault-history
Feature: Serve a vault cloned from its remote
  A server deployed with an empty vault folder clones the vault from A2KAY_VAULT_REMOTE, its
  LFS objects included, before it opens it: the "cloning" readiness stage (ADR 0066 decision 3).
  The clone keeps its upstream, so the server's sync pulls and pushes as on any vault. A folder
  that already holds a vault is served as it is; an empty folder with no remote is refused with
  its reason, never made into a vault.

  Scenario: An empty vault folder is cloned from its remote, attachments included, and served
    Given an empty folder the owner works in
    And A2KAY_VAULT_REMOTE names a remote another machine pushed a vault to
    And the vault is served over HTTP from this process
    When the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the output field "stage" is "ready"
    And the server log contains "a2kay: cloning: cloning the vault from A2KAY_VAULT_REMOTE"
    And the server log contains "a2kay: cloning: done in"
    And the vault file "Projects/8/README.md" contains "Fix the pier."
    And the vault file "Projects/8/attachments/pier.bin" contains "pier survey bytes"
    When the owner runs "git rev-parse --abbrev-ref @{upstream}"
    Then the output contains "origin/main"

  Scenario: After the clone, the server's sync pushes a new commit back to the remote
    Given an empty folder the owner works in
    And A2KAY_VAULT_REMOTE names a remote another machine pushed a vault to
    And the vault is served over HTTP from this process
    When the owner runs "a2kay entity create --type project --id 9 --title 'Pier lights' --body 'Light the pier.'"
    And the owner runs "a2kay sync"
    Then the exit code is "0"
    And the remote has the latest local commit

  Scenario: A folder that already holds a vault is served as it is, never cloned over
    Given an empty folder the owner works in
    And the owner runs "a2kay init"
    And A2KAY_VAULT_REMOTE names a remote another machine pushed a vault to
    And the vault is served over HTTP from this process
    When the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the server log does not contain "a2kay: cloning"
    And the vault holds no "Projects/8/README.md"

  Scenario: An empty folder with no remote is refused with its reason, never made into a vault
    Given an empty folder the owner works in
    When the owner runs "a2kay serve --transport http --port $PORT"
    Then the exit code is "1"
    And the output contains "a2kay: refused: "
    And the output contains "A2KAY_VAULT_REMOTE is not set"
    And the vault holds no ".a2kay"
