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

  Scenario: Init moves a vault's registers to lists
    Given the owner runs "a2kay init"
    And the vault file ".a2kay/ontology/list.yml" is deleted
    And the vault file ".a2kay/ontology/list_item.yml" is deleted
    And the owner puts the file ".a2kay/ontology/register.yml" in the vault containing:
      """
      name: register
      root_pattern: "Registers/{slug}/README.md"
      file_pattern: "{parent_path}/registers/{slug}/README.md"
      shape: container
      body: expected
      parents: [project, research]
      fields:
        - name: title
          type: string
          required: true
      """
    And the owner puts the file ".a2kay/ontology/register_item.yml" in the vault containing:
      """
      name: register_item
      file_pattern: "{parent_path}/{n:04}-{slug}.md"
      shape: leaf
      body: expected
      parents: [register]
      fields:
        - name: title
          type: string
          required: true
      """
    And the owner puts the file "Projects/harbor/README.md" in the vault containing:
      """
      ---
      title: Harbor
      type: project
      id: harbor
      ---
      Risks are in [[register/risks]].
      """
    And the owner puts the file "Projects/harbor/registers/risks/README.md" in the vault containing:
      """
      ---
      title: Risks
      type: register
      id: risks
      ---
      What may go wrong.
      """
    And the owner puts the file "Projects/harbor/registers/risks/0001-crane-may-fail.md" in the vault containing:
      """
      ---
      title: Crane may fail
      type: register_item
      id: "1"
      ---
      Rust on the boom.
      """
    When the owner runs "a2kay init"
    Then the exit code is "0"
    And the output contains "registers became lists"
    And the vault holds ".a2kay/ontology/list.yml"
    And the vault holds ".a2kay/ontology/list_item.yml"
    And the vault holds no ".a2kay/ontology/register*.yml"
    And the vault file ".a2kay/ontology/list_item.yml" contains "parents: [list]"
    And the vault file ".a2kay/ontology/list.yml" contains "item_fields"
    And the vault holds "Projects/harbor/lists/risks/README.md"
    And the vault holds "Projects/harbor/lists/risks/0001-crane-may-fail.md"
    And the vault holds no "Projects/harbor/registers"
    And the vault file "Projects/harbor/lists/risks/README.md" contains "type: list"
    And the vault file "Projects/harbor/lists/risks/0001-crane-may-fail.md" contains "type: list_item"
    And the vault file "Projects/harbor/README.md" contains "[[list/risks]]"
    When the owner runs "a2kay doctor"
    Then the exit code is "0"
    When the owner runs "a2kay init"
    Then the output does not contain "registers became lists"

  Scenario: Init renames the company's relationship so no field name has two types
    Given the owner runs "a2kay init"
    And the owner puts the file ".a2kay/ontology/company.yml" in the vault containing:
      """
      name: company
      file_pattern: Companies/{slug}/README.md
      shape: container
      fields:
        - name: title
          type: string
          required: true
        - name: relationship
          type: string
          required: false
          enum: [client, partner, vendor, prospect]
      """
    And the owner puts the file "Companies/acme/README.md" in the vault containing:
      """
      ---
      title: Acme
      type: company
      id: acme
      relationship: client
      ---
      Cranes.
      """
    When the owner runs "a2kay init"
    Then the exit code is "0"
    And the output contains "renamed the field relationship to relationship_type"
    And the vault file ".a2kay/ontology/company.yml" contains "name: relationship_type"
    And the vault file "Companies/acme/README.md" contains "relationship_type: client"
    When the owner runs "a2kay doctor"
    Then the exit code is "0"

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
