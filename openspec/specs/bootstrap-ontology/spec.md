# bootstrap-ontology Specification

## Purpose
TBD - created by archiving change a2kay-foundation. Update Purpose after archive.
## Requirements
### Requirement: Ten foundational kinds ship with the package

The system SHALL ship 10 foundational entity kinds with the a2kay package, packaged as bootstrap YAML files under `a2kay/bootstrap/ontology/`: `note`, `project`, `research`, `adr`, `scoping_doc`, `timeline`, `raw_signal`, `artifact`, `person`, `profile`. Each kind ships with schema, template, and file_pattern declared.

#### Scenario: All 10 kinds registered after bootstrap

- **WHEN** a fresh a2kay instance is initialized
- **THEN** `ontology.list()` returns exactly these 10 kinds: `note`, `project`, `research`, `adr`, `scoping_doc`, `timeline`, `raw_signal`, `artifact`, `person`, `profile`

### Requirement: Project kind requires Timeline

The system SHALL register the `project` kind with: `file_pattern="Projects/{id}-{slug}/README.md"`, `required_relations=[{name: "timeline", kind: "timeline", cardinality: 1}]`, `allowed_relations=[{name: "adr", cardinality: "0..n"}, {name: "raw_signal", cardinality: "0..n"}, {name: "artifact", cardinality: "0..n"}, {name: "scoping_doc", cardinality: "0..n"}]`, `on_create_emit=["timeline"]`.

#### Scenario: Creating Project auto-creates Timeline

- **WHEN** `entity.create(kind="project", id="200", slug="example")` is called
- **THEN** `Projects/200-example/README.md` is created
- **AND** `Projects/200-example/timeline.md` is created from the timeline template

### Requirement: Research kind structurally matches Project

The system SHALL register the `research` kind with: `file_pattern="Researches/{id}-{slug}/readme.md"`, `required_relations=[{name: "timeline", kind: "timeline", cardinality: 1}]`, `allowed_relations` similar to project (adr, raw_signal, artifact, scoping_doc), `on_create_emit=["timeline"]`.

#### Scenario: Research lower-case filename

- **WHEN** `entity.create(kind="research", id="139", slug="test")` is called
- **THEN** the file is created at `Researches/139-test/readme.md` (lower-case to match Robin's existing convention)

### Requirement: ADR kind nested under Project or Research

The system SHALL register the `adr` kind with: `file_pattern="{parent_path}/decisions/{n:04}-{slug}.md"` where `{parent_path}` resolves from the `parent` frontmatter ref; `required_relations=[{name: "parent", kind: "project|research", cardinality: 1}]`. Filenames pad `n` to 4 digits.

#### Scenario: ADR slot under Project

- **GIVEN** project P136 exists at `Projects/136-a2kay/`
- **WHEN** `entity.create(kind="adr", parent="P136", n=14, slug="example")` is called
- **THEN** the file is created at `Projects/136-a2kay/decisions/0014-example.md`

### Requirement: Profile kind is a singleton with a kernel + distilled overlay shape

The system SHALL register the `profile` kind with: `file_pattern="Profile/me.md"`, `cardinality_per_instance=1`. `Profile/me.md` is the human-authored kernel (declared identity), canonical and never silently machine-mutated. The system SHALL reserve a companion overlay path `Profile/me.distilled.md` for an agent-regenerated distillation (backlinks + recent activity); v0.1 ships only the file shape — the regen job is Phase 2. The graph indexer SHALL skip any `*.distilled.md` file so the overlay never pollutes the graph or counts as an entity. Attempting to create a second profile entity MUST fail per the OntologyEngine cardinality rule.

#### Scenario: Second profile creation rejected

- **GIVEN** a profile entity already exists
- **WHEN** `entity.create(kind="profile", id="another")` is called
- **THEN** the call fails with reason `cardinality_exceeded`

#### Scenario: Distilled overlay is indexer-skipped

- **GIVEN** a file `Profile/me.distilled.md` exists alongside `Profile/me.md`
- **WHEN** the graph indexer runs over the vault
- **THEN** `me.distilled.md` is not indexed as an entity
- **AND** its wikilinks do not create edges

### Requirement: Person kind sits in People

The system SHALL register the `person` kind with: `file_pattern="People/{slug}.md"`, optional `allowed_relations` to `profile` (1:0..1).

#### Scenario: Person creation lands under People

- **WHEN** `entity.create(kind="person", slug="morgan", frontmatter={"display_name": "Morgan"})` is called
- **THEN** the file is created at `People/morgan.md`

### Requirement: Timeline, RawSignal, Artifact, ScopingDoc patterns

The system SHALL register:
- `timeline` with `file_pattern="{parent_path}/timeline.md"`, `required_relations=[{name: "of", kind: "project|research", cardinality: 1}]`, `cardinality_per_instance_per_parent=1`
- `raw_signal` with `file_pattern="{parent_path}/raw-md/{slug}.md"`, schema requires `attachment` + `attachment_role: source` + `conversion` block
- `artifact` with `file_pattern="{parent_path}/artifacts-md/{slug}.md"`, schema requires `attachment` + `attachment_role: export` + `conversion` block
- `scoping_doc` with `file_pattern="{parent_path}/scoping/{slug}.md"`, `required_relations=[{name: "parent", kind: "project|research", cardinality: 1}]`

#### Scenario: Timeline cardinality enforced per project

- **GIVEN** project P136 already has a `timeline.md`
- **WHEN** a second `entity.create(kind="timeline", parent="P136")` is attempted
- **THEN** the call fails with reason `cardinality_per_parent_exceeded`

### Requirement: Note kind is the default fallback

The system SHALL register the `note` kind with: `file_pattern="Notes/{slug}.md"`, minimal required frontmatter (`id`, `title`). The `note` kind serves as the default landing place for files that don't match any other kind's pattern (resolved during `admin.reconcile`).

#### Scenario: Untyped root file proposed as note

- **GIVEN** a file `Untitled 23.md` exists at vault root
- **WHEN** `admin.reconcile()` is run
- **THEN** the file is proposed to be moved to `Notes/<slug>.md` (interactive confirm required; never silent)

### Requirement: Bootstrap is overridable

The system SHALL allow users to override any bootstrapped kind by calling `ontology.update(kind=…, …)`. Overrides persist in `.a2kay/ontology/<kind>.yml` at the vault root (portable; per the vault-layout capability) and take precedence over the package's bootstrap default.

#### Scenario: User customizes Project file_pattern

- **GIVEN** the bootstrap registered `project` with `file_pattern="Projects/{id}-{slug}/README.md"`
- **WHEN** `ontology.update(kind="project", file_pattern="Initiatives/{id}-{slug}/README.md")` is called
- **THEN** `ontology.describe("project")` returns the new pattern
- **AND** new project creations use `Initiatives/...`

