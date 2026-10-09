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

  Scenario: The none pack gives only the kernel kinds
    When the owner runs "a2kay init --pack none"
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
