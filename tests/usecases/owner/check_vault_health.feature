@owner @spec:serve-single-owner @spec:validation-service @spec:graph-index @spec:vault-history
Feature: Check vault health
  The owner lints every file with the rules a write applies and lists broken links, and
  asks the running server how it and its history are doing.

  Background:
    Given an empty folder the owner works in
    And the owner runs "a2kay init"
    And the owner runs "a2kay entity create --type project --id 8 --title 'Dock repair' --body 'Fix the pier.'"
    And the owner runs "a2kay entity create --type project --id 7 --title 'Harbor migration' --body 'Needs [[project/8]].'"

  Scenario: A healthy vault passes doctor, and status reports the server and its history
    When the owner runs "a2kay doctor"
    Then the exit code is "0"

  @net @subprocess
  Scenario: Beside a running server, doctor still runs and status reports the server and its history
    Given the vault is served over HTTP
    When the owner runs "a2kay doctor"
    Then the exit code is "0"
    When the owner runs "a2kay status --port $PORT"
    Then the exit code is "0"
    And the output contains "server up"
    And the output contains "a2kay: history"

  @bug:a2kay-0xf
  Scenario: After a deletion and a reindex, doctor still reports links to the deleted entity
    When the vault file "Projects/8/README.md" is deleted
    And the owner runs "a2kay admin reindex"
    And the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "project/8"

  @bug:a2kay-wtj
  Scenario: A file whose frontmatter does not parse is reported, not a crash
    When the owner puts the file "Projects/9/README.md" in the vault containing:
      """
      ---
      title: [unclosed
      type: project
      ---
      Draft.
      """
    And the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "Projects/9/README.md: frontmatter does not parse"

  @bug:a2kay-b8i1
  Scenario: A set holding the same member twice is reported
    When the owner puts the file "Projects/8/README.md" in the vault containing:
      """
      ---
      title: Dock repair
      type: project
      id: "8"
      tags: [pier, pier]
      ---
      Fix the pier.
      """
    And the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "'pier' is in the set twice"

  @spec:observation-kind
  Scenario: An observation that says its source is lost is listed as information and does not fail doctor
    When the owner puts the file "Observations/2026/10/gauge-high.md" in the vault containing:
      """
      ---
      type: observation
      title: Robin Vale reported gauge 3 reads 40 cm high
      date: 2026-10-09
      source_lost: Archive research fact; the gauge log was never recorded
      ---
      ## Observed
      Gauge 3 read 40 cm high.
      """
    And the owner runs "a2kay doctor"
    Then the exit code is "0"
    And the output contains "source_lost"
    And the output contains "observation/gauge-high: source lost: Archive research fact"
    And the output contains "info"

  Scenario: A decision that names no record and does not say it is lost is reported, as it is refused on write
    When the owner puts the file "Projects/8/README.md" in the vault containing:
      """
      ---
      title: Dock repair
      type: project
      id: "8"
      ---
      Fix the pier.
      """
    And the owner puts the file "Projects/8/decisions/0001-use-oak.md" in the vault containing:
      """
      ---
      type: decision
      title: Use oak
      decided_by: person/robin
      ---
      Notes.
      """
    And the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "missing:one of derived_from or source_lost"
