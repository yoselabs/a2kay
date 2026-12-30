@owner @spec:vault-sync @spec:vault-layout @bug:a2kay-sk1e
Feature: Migrate an older vault at start
  A server whose vault records an older format than this a2kay's migrates it itself, only when that
  loses nothing and nothing is in the way: the plan is lossless, the tree clean, no conflict lock, no other
  a2kay serving the vault, and the upstream not newer than this a2kay. It does what `a2kay migrate` does: tags
  HEAD, one commit naming the format, a push. Anything else is refused, naming what to do, and nothing is written.

  Background:
    Given a vault with no jobs

  Scenario: A lossless plan on a clean tree is migrated in one commit, pushed, and served
    Given the vault is at format 13 and its upstream is at format 13
    When the vault is served over HTTP from this process
    And the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the output field "stage" is "ready"
    And the vault file ".a2kay/vault-format.yml" contains "format: 15"
    When the owner runs "git log --format=%s"
    Then the output contains "a2kay migrate: vault format 13 -> 15"
    When the owner runs "git rev-list --count HEAD"
    Then the output contains "3"
    When the owner runs "git tag --list"
    Then the output contains "a2kay/pre-migrate-format-13-"
    When the owner runs "git status --porcelain"
    Then the output is ""
    And the remote has the latest local commit

  @bug:a2kay-k6om
  Scenario: Two servers on one upstream both migrate, and neither is left in a merge
    Given the vault is at format 13 and its upstream is at format 13
    And another server migrates and pushes the upstream just after this server reads it
    When the vault is served over HTTP from this process
    And the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the output field "stage" is "ready"
    Then the server log contains "committed but not pushed"
    When the owner runs "git fetch -q"
    And the owner runs "git diff origin/main"
    Then the output is ""
    When the owner runs "git -c user.name=Robin -c user.email=robin@example.test merge --no-edit origin/main"
    Then the exit code is "0"
    When the owner runs "git rev-parse -q --verify MERGE_HEAD"
    Then the exit code is "1"
    When the owner runs "git diff origin/main"
    Then the output is ""

  Scenario: A vault with no upstream is migrated and served, with nothing to push
    Given the vault is at format 13 under git, with no upstream
    When the vault is served over HTTP from this process
    And the owner runs "a2kay health --port $PORT"
    Then the exit code is "0"
    And the vault file ".a2kay/vault-format.yml" contains "format: 15"
    When the owner runs "git log --format=%s"
    Then the output contains "a2kay migrate: vault format 13 -> 15"

  Scenario: A lossy plan is refused naming its files and how to migrate, and nothing is written
    Given the vault is at format 13 and its upstream is at format 13
    And the owner puts the file "Notes/old-todo.md" in the vault containing:
      """
      ---
      type: action_item
      title: Call the harbour office
      ---
      Call the harbour office about the pier.
      """
    And the owner runs "git add -A"
    And the owner runs "git -c user.name=Robin -c user.email=robin@example.test commit -qm todo"
    And the vault's files and commit are noted
    When the vault is served over HTTP from this process, and it refuses to start
    Then the server log contains "needs a supervised migration"
    And the server log contains "Notes/old-todo.md: deleted"
    And the server log contains "a2kay migrate --dry-run"
    And the vault's files and commit are as they were noted
    When the owner runs "git tag --list"
    Then the output is ""

  Scenario: A dirty tree is refused and nothing is written
    Given the vault is at format 13 and its upstream is at format 13
    And the owner puts the file "Notes/draft.md" in the vault containing:
      """
      Not committed yet.
      """
    And the vault's files and commit are noted
    When the vault is served over HTTP from this process, and it refuses to start
    Then the server log contains "uncommitted"
    And the vault's files and commit are as they were noted
    When the owner runs "git tag --list"
    Then the output is ""

  Scenario: A conflict lock is refused and nothing is written
    Given the vault is at format 13 and its upstream is at format 13
    And the vault is in a merge conflict on "Notes/pier.md"
    And the vault's files and commit are noted
    When the vault is served over HTTP from this process, and it refuses to start
    Then the server log contains "conflict lock"
    And the server log contains "Notes/pier.md"
    And the vault's files and commit are as they were noted
    When the owner runs "git tag --list"
    Then the output is ""

  @bug:a2kay-izad
  Scenario: A vault another a2kay keeps serving is refused after a bounded wait and nothing is written
    Given the vault is at format 13 and its upstream is at format 13
    And another a2kay holds the vault and keeps serving
    And the vault's files and commit are noted
    When the vault is served over HTTP from this process, and it refuses to start
    Then the server log contains "is already serving vault"
    And the vault's files and commit are as they were noted

  @bug:a2kay-izad
  Scenario: A restart waits for the previous server to release the vault and migrates by itself
    Given the vault is at format 13 and its upstream is at format 13
    And another a2kay holds the vault and releases it during restart
    When the vault is served over HTTP from this process
    Then the server log contains "ready"
    And the vault file ".a2kay/vault-format.yml" contains "format: 15"

  @bug:a2kay-izad
  Scenario: A restart of a current vault waits for the previous server and comes up by itself
    Given another a2kay holds the vault and releases it during restart
    When the vault is served over HTTP from this process
    Then the server log contains "ready"

  @bug:a2kay-izad
  Scenario: A second server on a current vault is refused while the healthy owner keeps serving
    Given another a2kay holds the vault and keeps serving
    And the vault's files and commit are noted
    When the vault is served over HTTP from this process, and it refuses to start
    Then the server log contains "is already serving vault"
    And the vault's files and commit are as they were noted

  Scenario: An upstream in a newer format than this a2kay is refused and nothing is written
    Given the vault is at format 13 and its upstream is at format 16
    And the vault's files and commit are noted
    When the vault is served over HTTP from this process, and it refuses to start
    Then the server log contains "format 16"
    And the server log contains "update a2kay"
    And the vault's files and commit are as they were noted

  Scenario: An unreachable upstream is refused and nothing is written
    Given the vault is at format 13 and its upstream is at format 13
    And the vault's upstream is unreachable
    And the vault's files and commit are noted
    When the vault is served over HTTP from this process, and it refuses to start
    Then the server log contains "upstream"
    And the vault's files and commit are as they were noted
    When the owner runs "git tag --list"
    Then the output is ""

  Scenario: A vault that is not under git is refused and nothing is written
    Given the vault file ".a2kay/vault-format.yml" is deleted
    And the vault is not under git
    When the vault is served over HTTP from this process, and it refuses to start
    Then the server log contains "needs a supervised migration"
    And the server log contains "not under git"
    And the vault holds no ".a2kay/vault-format.yml"

  Scenario: The next agent session is told of an automatic migration, and the one after is not
    Given the vault is at format 13 and its upstream is at format 13
    When the vault is served over HTTP from this process
    And the agent connects as client "pier-desk" through "http"
    And the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "notices" contains "migrated format 13 to 15"
    And the result field "notices" contains "files, commit "
    When someone else connects as client "harbor-desk" through "http"
    And someone else calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "notices" has 0 items

  Scenario: The owner sees the notice on the status surfaces without taking it from the agent
    Given the vault is at format 13 and its upstream is at format 13
    When the vault is served over HTTP from this process
    And the owner runs "a2kay admin history_status"
    Then the output contains "migrated format 13 to 15"
    When the agent connects as client "pier-desk" through "http"
    And the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "notices" contains "migrated format 13 to 15"

  Scenario: A notice no agent has read yet survives a restart of the server
    Given the vault is at format 13 and its upstream is at format 13
    When the vault is served over HTTP from this process
    And the HTTP server restarts
    And the agent connects as client "pier-desk" through "http"
    And the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "notices" contains "migrated format 13 to 15"

  Scenario: A server that migrated nothing raises no notice
    Given the vault is served over HTTP from this process
    When the agent connects as client "pier-desk" through "http"
    And the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "notices" has 0 items

  Scenario: A notice an agent has read does not come back after a restart
    Given the vault is at format 13 and its upstream is at format 13
    When the vault is served over HTTP from this process
    And the agent connects as client "pier-desk" through "http"
    And the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "notices" contains "migrated format 13 to 15"
    When the HTTP server restarts
    And the agent connects as client "pier-desk" through "http"
    And the agent calls "find" with:
      """
      {"type": "project"}
      """
    Then the result field "notices" has 0 items
