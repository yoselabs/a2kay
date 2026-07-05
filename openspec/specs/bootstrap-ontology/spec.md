# bootstrap-ontology Specification

## Purpose
TBD - created by archiving change a2kay-foundation. Update Purpose after archive.
## Requirements
### Requirement: Ten foundational types ship with the package

The system SHALL ship 10 foundational entity types with the a2kay package, packaged as bootstrap YAML files under `a2kay/bootstrap/ontology/`: `note`, `project`, `research`, `adr`, `scoping_doc`, `timeline`, `raw_signal`, `artifact`, `person`, `profile`. Each type ships with schema, template, `file_pattern`, and an explicit `shape` (`leaf` or `container`) that agrees with its `file_pattern` so no shape is inferred at runtime and no `schema_shape_mismatch` finding is raised on the shipped ontology.

#### Scenario: All 10 types registered after bootstrap

- **WHEN** a fresh a2kay instance is initialized
- **THEN** `ontology.list()` returns exactly these 10 types: `note`, `project`, `research`, `adr`, `scoping_doc`, `timeline`, `raw_signal`, `artifact`, `person`, `profile`

#### Scenario: Every shipped type declares a shape consistent with its pattern

- **WHEN** a fresh a2kay instance is initialized and `validate_vault` runs
- **THEN** every shipped type has an explicit `shape` declared
- **AND** no `schema_shape_mismatch` finding is reported for any shipped type

### Requirement: Project type requires Timeline

The system SHALL register the `project` type with: `file_pattern="Projects/{id}-{slug}/README.md"`, `required_relations=[{name: "timeline", type: "timeline", cardinality: "1"}]`, `allowed_relations=[{name: "adr", type: "adr", cardinality: "0..n"}, {name: "raw_signal", type: "raw_signal", cardinality: "0..n"}, {name: "artifact", type: "artifact", cardinality: "0..n"}, {name: "scoping_doc", type: "scoping_doc", cardinality: "0..n"}]`. The `project` type SHALL NOT declare `on_create_emit`; auto-emit of the required card-1 `timeline` companion is derived from composition.

#### Scenario: Creating Project auto-creates Timeline

- **WHEN** `entity.create(type="project", id="200", slug="example")` is called
- **THEN** `Projects/200-example/README.md` is created
- **AND** `Projects/200-example/timeline.md` is created from the timeline template

### Requirement: Research type structurally matches Project

The system SHALL register the `research` type with: `file_pattern="Researches/{id}-{slug}/readme.md"`, `required_relations=[{name: "timeline", type: "timeline", cardinality: "1"}]`, `allowed_relations` similar to project (adr, raw_signal, artifact, scoping_doc). The `research` type SHALL NOT declare `on_create_emit`; auto-emit of the required card-1 `timeline` companion is derived from composition.

#### Scenario: Research lower-case filename

- **WHEN** `entity.create(type="research", id="139", slug="test")` is called
- **THEN** the file is created at `Researches/139-test/readme.md` (lower-case to match Robin's existing convention)

#### Scenario: Research auto-creates Timeline from composition

- **WHEN** `entity.create(type="research", id="141", slug="example")` is called
- **THEN** `Researches/141-example/readme.md` is created
- **AND** `Researches/141-example/timeline.md` is created from the timeline template

### Requirement: ADR type nested under Project or Research

The system SHALL register the `adr` type with: `file_pattern="{parent_path}/decisions/{n:04}-{slug}.md"` where `{parent_path}` resolves from the parent context at creation. The `adr` type SHALL NOT declare a child-side required parent relation; its valid parents (`project`, `research`) are derived from the parents whose composition includes `adr`. Filenames pad `n` to 4 digits.

#### Scenario: ADR slot under Project

- **GIVEN** project P136 exists at `Projects/136-a2kay/`
- **WHEN** `entity.create(type="adr", parent="P136", n=14, slug="example")` is called
- **THEN** the file is created at `Projects/136-a2kay/decisions/0014-example.md`

#### Scenario: ADR valid parents derived from composition

- **WHEN** the system resolves which types may parent an `adr`
- **THEN** it returns `project` and `research` (the types whose composition includes `adr`), without `adr` declaring a parent relation

### Requirement: Profile type is a singleton with a kernel + distilled overlay shape

The system SHALL register the `profile` type with: `file_pattern="Profile/me.md"`, `cardinality_per_instance=1`. `Profile/me.md` is the human-authored kernel (declared identity), canonical and never silently machine-mutated. The system SHALL reserve a companion overlay path `Profile/me.distilled.md` for an agent-regenerated distillation (backlinks + recent activity); v0.1 ships only the file shape — the regen job is Phase 2. The graph indexer SHALL skip any `*.distilled.md` file so the overlay never pollutes the graph or counts as an entity. Attempting to create a second profile entity MUST fail per the OntologyEngine cardinality rule.

#### Scenario: Second profile creation rejected

- **GIVEN** a profile entity already exists
- **WHEN** `entity.create(type="profile", id="another")` is called
- **THEN** the call fails with reason `cardinality_exceeded`

#### Scenario: Distilled overlay is indexer-skipped

- **GIVEN** a file `Profile/me.distilled.md` exists alongside `Profile/me.md`
- **WHEN** the graph indexer runs over the vault
- **THEN** `me.distilled.md` is not indexed as an entity
- **AND** its wikilinks do not create edges

### Requirement: Person type sits in People

The system SHALL register the `person` type with: `file_pattern="People/{slug}.md"`, optional `allowed_relations` to `profile` (1:0..1).

#### Scenario: Person creation lands under People

- **WHEN** `entity.create(type="person", slug="morgan", frontmatter={"title": "Morgan"})` is called
- **THEN** the file is created at `People/morgan.md`

### Requirement: Timeline, RawSignal, Artifact, ScopingDoc patterns

The system SHALL register:
- `timeline` with `file_pattern="{parent_path}/timeline.md"`. `timeline` SHALL NOT declare `cardinality_per_instance_per_parent` or a child-side parent relation; the "one timeline per parent" constraint is expressed by each parent's required card-1 `timeline` composition and enforced by the child-create referential check.
- `raw_signal` with `file_pattern="{parent_path}/raw-md/{slug}.md"`, schema requires `attachment` + `attachment_role: source` + `conversion` block
- `artifact` with `file_pattern="{parent_path}/artifacts-md/{slug}.md"`, schema requires `attachment` + `attachment_role: export` + `conversion` block
- `scoping_doc` with `file_pattern="{parent_path}/scoping/{slug}.md"`. `scoping_doc` SHALL NOT declare a child-side required parent relation; its valid parents (`project`, `research`) are derived from composition.

#### Scenario: Timeline cardinality enforced per project

- **GIVEN** project P136 already has a `timeline.md`
- **WHEN** a second `entity.create(type="timeline", parent="P136")` is attempted
- **THEN** the call fails with reason `cardinality_per_parent_exceeded`

#### Scenario: raw-md and artifacts-md are card-n grouping folders

- **GIVEN** `raw_signal` and `artifact` have composition maximum greater than 1 under their parents
- **WHEN** the first `raw_signal` is created under a project
- **THEN** it is written under `{parent_path}/raw-md/` and the folder materializes

### Requirement: Note type is the default fallback

The system SHALL register the `note` type with: `file_pattern="Notes/{slug}.md"`, minimal required frontmatter (`id`, `title`). The `note` type serves as the default landing place for files that don't match any other type's pattern (resolved during `admin.reconcile`).

#### Scenario: Untyped root file proposed as note

- **GIVEN** a file `Untitled 23.md` exists at vault root
- **WHEN** `admin.reconcile()` is run
- **THEN** the file is proposed to be moved to `Notes/<slug>.md` (interactive confirm required; never silent)

### Requirement: Bootstrap is overridable

The system SHALL allow users to override any bootstrapped type by calling `ontology.update(type=…, …)`. Overrides persist in `.a2kay/ontology/<type>.yml` at the vault root (portable; per the vault-layout capability) and take precedence over the package's bootstrap default.

#### Scenario: User customizes Project file_pattern

- **GIVEN** the bootstrap registered `project` with `file_pattern="Projects/{id}-{slug}/README.md"`
- **WHEN** `ontology.update(type="project", file_pattern="Initiatives/{id}-{slug}/README.md")` is called
- **THEN** `ontology.describe("project")` returns the new pattern
- **AND** new project creations use `Initiatives/...`

### Requirement: Every shipped type declares a when_to_use trigger

Each of the 10 bootstrap types SHALL declare a non-empty `when_to_use` trigger — a one-line description of when an agent should reach for that type — so the shipped ontology passes the meta-schema's `when_to_use` requirement and `intro` can present a type menu.

#### Scenario: All shipped types carry a when_to_use trigger

- **WHEN** a fresh a2kay instance is initialized
- **THEN** every one of the 10 shipped types has a non-empty `when_to_use` string
- **AND** the shipped ontology loads clean (no missing-`when_to_use` finding)

