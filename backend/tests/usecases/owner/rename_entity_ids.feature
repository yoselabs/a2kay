@owner @spec:vault-layout @spec:id-links
Feature: Rename entity ids
  The owner gives entities better ids in one pass: files move to where the new id is placed,
  every link follows, and the old ids are never given out again. The server is stopped.

  Background:
    Given an empty folder the owner works in
    And the owner runs "a2kay init"
    And the owner runs "a2kay entity create --type person --id 3 --title 'Robin Vale' --body 'Works at Acme.'"
    And the owner runs "a2kay entity create --type project --id 7 --title 'Harbor migration' --body 'Led by [[person/3|3]].'"
    And the owner puts the file "Projects/7/notes.md" in the vault containing:
      """
      ---
      title: Notes
      owner: [[person/3|3]]
      ---
      Ask [[person/3]] or [[person/3|Robin]] or [[person/3#Bio|person/3]]. Bare [[3]] too.
      """
    And the owner puts the file ".a2kay/config.yml" in the vault containing:
      """
      root: project/7
      """

  Scenario: A dry run prints the plan and changes nothing
    When the owner runs "a2kay admin reid person/3 person/robin-vale --dry-run"
    Then the exit code is "0"
    And the output contains "move People/3 -> People/robin-vale (folder)"
    And the output contains "rewrite Projects/7/notes.md: 4 reference(s)"
    And the output contains "dry run: nothing was written"
    And the vault holds "People/3/README.md"
    And the vault holds no "People/robin-vale/README.md"

  Scenario: A rename moves the file, follows every link form and retires the old id
    When the owner runs "a2kay admin reid person/3 person/robin-vale"
    Then the exit code is "0"
    And the vault holds "People/robin-vale/README.md"
    And the vault holds no "People/3/README.md"
    And the vault file "Projects/7/notes.md" contains "[[person/robin-vale]] or [[person/robin-vale|Robin]] or [[person/robin-vale#Bio|person/robin-vale]]"
    And the vault file "Projects/7/notes.md" contains "owner: [[person/robin-vale|robin-vale]]"
    And the vault file ".a2kay/retired-ids.json" contains "3"
    And the vault file "People/robin-vale/README.md" contains "- '3'"
    When the owner runs "a2kay admin reindex"
    And the owner runs "a2kay graph backlinks --type person --id robin-vale"
    Then the output contains "project/7"
    When the owner runs "a2kay entity read --ref person/robin-vale"
    Then the exit code is "0"

  Scenario: A second run of the same map changes nothing
    Given the owner puts the file "map.json" in the vault containing:
      """
      {"person/3": "person/robin-vale", "project/7": "project/harbor-migration"}
      """
    When the owner runs "a2kay admin reid --map map.json"
    Then the exit code is "0"
    And the vault holds "Projects/harbor-migration/notes.md"
    And the vault file ".a2kay/config.yml" contains "root: project/harbor-migration"
    When the owner runs "a2kay admin reid --map map.json"
    Then the exit code is "0"
    And the output contains "2 already done"
    And the output contains "nothing to rename"

  Scenario: A new id that is live, retired or not an id is refused before anything changes
    Given the owner runs "a2kay entity create --type person --id 4 --title 'Sam Doe' --body 'x'"
    When the owner runs "a2kay admin reid person/3 person/4"
    Then the exit code is "1"
    And the output contains "already a live entity"
    When the owner runs "a2kay admin reid person/3 'person/robin vale'"
    Then the exit code is "1"
    And the output contains "id grammar"
    When the owner runs "a2kay admin reid person/3 project/robin-vale"
    Then the exit code is "1"
    And the output contains "keeps the kind"
    And the vault holds "People/3/README.md"

  @bug:a2kay-es7d.5
  Scenario Outline: A new id outside letters, digits, dot, underscore and hyphen is refused and nothing moves
    When the owner runs "a2kay admin reid person/3 person/<id>"
    Then the exit code is not "0"
    And the vault holds "People/3/README.md"

    Examples:
      | id       |
      | 'a b'    |
      | 'a#b'    |
      | 'Zoë'    |
