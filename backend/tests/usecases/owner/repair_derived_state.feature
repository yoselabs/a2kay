@owner @spec:vault-layout @spec:graph-index @spec:vault-search @spec:surface-reconciler
Feature: Repair derived state
  The graph and search indexes are rebuildable from the vault files, so the owner can
  throw them away, rebuild them, or pull hand edits into them.

  Background:
    Given an empty folder the owner works in
    And the owner runs "a2kay init"
    And the owner runs "a2kay entity create --type project --id 8 --title 'Dock repair' --body 'Fix the pier.'"
    And the owner runs "a2kay entity create --type project --id 7 --title 'Harbor migration' --body 'Needs [[project/8]].'"

  Scenario: Reindex rebuilds a lost graph from the vault files
    Given the config home file "a2kay/default/graph.sqlite" is deleted
    When the owner runs "a2kay admin reindex"
    Then the exit code is "0"
    When the owner runs "a2kay graph backlinks --type project --id 8"
    Then the output contains "project/7"

  Scenario: Reconcile picks up an edit made by hand
    When the owner puts the file "Projects/8/README.md" in the vault containing:
      """
      ---
      title: Dock repair
      type: project
      id: "8"
      ---
      Fix the pier before [[project/7]] starts.
      """
    And the owner runs "a2kay admin reconcile"
    Then the exit code is "0"
    When the owner runs "a2kay graph backlinks --type project --id 7"
    Then the output contains "project/8"

  @bug:a2kay-0xf
  Scenario: Reindex drops the node of a deleted file
    When the vault file "Projects/7/README.md" is deleted
    And the owner runs "a2kay admin reindex"
    And the owner runs "a2kay graph backlinks --type project --id 8"
    Then the output does not contain "project/7"

  @bug:a2kay-sdx
  Scenario: A corrupt graph index is rebuilt from the vault on open
    Given the config home file "a2kay/default/graph.sqlite" is corrupted
    When the owner runs "a2kay graph backlinks --type project --id 8"
    Then the exit code is "0"
    And the output contains "project/7"

  @bug:a2kay-qxw
  Scenario: Resyncing link names leaves links inside code spans as written
    Given the owner puts the file "Projects/7/README.md" in the vault containing:
      """
      ---
      title: Harbor migration
      type: project
      id: "7"
      ---
      Needs [[project/8|Old name]], written `[[project/8|Old name]]`.
      """
    And the owner runs "a2kay admin reconcile"
    When the owner runs "a2kay admin resync_link_names"
    Then the vault file "Projects/7/README.md" contains "Needs [[project/8|Dock repair]]"
    And the vault file "Projects/7/README.md" contains "`[[project/8|Old name]]`"

  Scenario Outline: A damaged derived file is set aside and rebuilt on the next open, whatever its damage
    Given the owner runs "a2kay admin reindex"
    And the config home file "a2kay/default/<file>" is <damage>
    When the owner runs "a2kay admin reindex"
    Then the exit code is "0"
    When the owner runs "a2kay find --text 'pier'"
    Then the output contains "project/8"
    And the config home holds "a2kay/default/<file>.corrupt-*"
    When the owner runs "a2kay graph backlinks --type project --id 8"
    Then the output contains "project/7"

    Examples:
      | file               | damage    |
      | graph.sqlite       | truncated |
      | search.sqlite      | corrupted |
      | search.sqlite      | truncated |
      | embed-cache.sqlite | corrupted |
      | embed-cache.sqlite | truncated |

  # The graph's name keys come from code; a file whose content did not change is not re-upserted, so a key rule
  # that changed (the identity profile answers only to its address) must still reach the unchanged files.
  Scenario: Reindex drops a name an older build gave the identity profile
    Given the owner runs "a2kay entity create --type person --id 7 --title 'Ada Quill'"
    And the owner runs "a2kay entity create --type profile --id me --title 'Ada Quill'"
    And the graph index still holds "Ada Quill" as a name of "profile/me"
    When the owner runs "a2kay admin reindex"
    And the owner runs "a2kay read 'Ada Quill'"
    Then the exit code is "0"
    And the output contains "person/7"
