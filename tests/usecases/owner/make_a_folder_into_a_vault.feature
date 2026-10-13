@owner @spec:vault-layout @spec:bootstrap-ontology @spec:ontology-packs
Feature: Make a folder into a vault
  The owner turns an empty folder into a knowledge base. Config travels with the folder;
  derived data and secrets stay on this machine.

  Background:
    Given an empty folder the owner works in

  Scenario: Init writes the vault's config and keeps derived data outside it
    When the owner runs "a2kay init"
    Then the exit code is "0"
    And the output contains "created the knowledge base"
    And the output contains "not a git repository yet"
    And the vault holds ".a2kay/ontology/project.yml"
    And the vault holds ".gitignore"
    And the vault holds ".gitattributes"
    When the owner runs "a2kay doctor"
    Then the exit code is "0"
    And the vault holds no "**/*.sqlite"
    And the config home holds "a2kay/default/graph.sqlite"

  Scenario: Init on an existing vault updates it and keeps the owner's own ignore lines
    Given the owner runs "a2kay init"
    And the owner puts the file ".gitignore" in the vault containing:
      """
      scratch/
      """
    When the owner runs "a2kay init"
    Then the exit code is "0"
    And the output contains "updated the knowledge base"
    And the vault file ".gitignore" contains "scratch/"

  @bug:a2kay-w9bm
  Scenario: Init keeps bytecode and the scratch files of the owner's tools out of history
    Given the owner runs "git init -q"
    When the owner runs "a2kay init"
    And the owner runs "git check-ignore .a2kay/jobs/__pycache__/stamp.cpython-312.pyc Notes/.DS_Store Notes/._Harbor.md Notes/Thumbs.db Notes/~$deck.pptx Notes/.~lock.deck.pptx# Notes/Harbor.md.swp"
    Then the output contains ".a2kay/jobs/__pycache__/stamp.cpython-312.pyc"
    And the output contains "Notes/.DS_Store"
    And the output contains "Notes/._Harbor.md"
    And the output contains "Notes/Thumbs.db"
    And the output contains "Notes/~$deck.pptx"
    And the output contains "Notes/.~lock.deck.pptx#"
    And the output contains "Notes/Harbor.md.swp"
    When the owner runs "git check-ignore Projects/7/README.md"
    Then the exit code is "1"

  Scenario: Init renames the marker of a vault made before packs became plugins
    Given the owner puts the file ".a2kay/pack.yml" in the vault containing:
      """
      version: 1
      installed:
        - kernel
      """
    When the owner runs "a2kay init"
    Then the exit code is "0"
    And the output contains "updated the knowledge base"
    And the vault holds ".a2kay/plugin.yml"
    And the vault holds no ".a2kay/pack.yml"

  Scenario: The none plugin gives only the kernel kinds
    When the owner runs "a2kay init --plugin none"
    Then the vault holds ".a2kay/ontology/profile.yml"
    And the vault holds no ".a2kay/ontology/project.yml"
    And the vault holds no ".a2kay/jobs/*.py"

  Scenario: A file under Archive is kept on disk but never checked
    Given the owner runs "a2kay init"
    And the owner puts the file "Archive/old-pier.md" in the vault containing:
      """
      ---
      title: Old pier
      type: project
      id: "90"
      ---
      See [[project/404]].
      """
    When the owner runs "a2kay doctor"
    Then the exit code is "0"
    And the output does not contain "project/404"
    And the vault holds "Archive/old-pier.md"

  Scenario: A command on a folder that is not a vault is refused and writes nothing
    When the owner runs "a2kay doctor"
    Then the exit code is "1"
    And the output contains "run `a2kay init` here first"
    And the vault holds no ".a2kay"
