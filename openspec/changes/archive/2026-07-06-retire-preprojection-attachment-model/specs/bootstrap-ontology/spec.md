## RENAMED Requirements

- FROM: `### Requirement: Ten foundational types ship with the package`
- TO: `### Requirement: Foundational types ship with the package`

- FROM: `### Requirement: Timeline, RawSignal, Artifact, ScopingDoc patterns`
- TO: `### Requirement: Timeline, Artifact, ScopingDoc patterns`

## MODIFIED Requirements

### Requirement: Foundational types ship with the package

The system SHALL ship 9 foundational entity types with the a2kay package, packaged as bootstrap YAML files under `a2kay/bootstrap/ontology/`: `note`, `project`, `research`, `adr`, `scoping_doc`, `timeline`, `artifact`, `person`, `profile`. Each type ships with schema, template, `file_pattern`, and an explicit `shape` (`leaf` or `container`) that agrees with its `file_pattern` so no shape is inferred at runtime and no `schema_shape_mismatch` finding is raised on the shipped ontology.

#### Scenario: All 9 types registered after bootstrap

- **WHEN** a fresh a2kay instance is initialized
- **THEN** `ontology.list()` returns exactly these 9 types: `note`, `project`, `research`, `adr`, `scoping_doc`, `timeline`, `artifact`, `person`, `profile`

#### Scenario: Every shipped type declares a shape consistent with its pattern

- **WHEN** a fresh a2kay instance is initialized and `validate_vault` runs
- **THEN** every shipped type has an explicit `shape` declared
- **AND** no `schema_shape_mismatch` finding is reported for any shipped type

### Requirement: Project type requires Timeline

The system SHALL register the `project` type with: `file_pattern="Projects/{id}-{slug}/README.md"`, `required_relations=[{name: "timeline", type: "timeline", cardinality: "1"}]`, `allowed_relations=[{name: "adr", type: "adr", cardinality: "0..n"}, {name: "artifact", type: "artifact", cardinality: "0..n"}, {name: "scoping_doc", type: "scoping_doc", cardinality: "0..n"}]`. The `project` type SHALL NOT declare `on_create_emit`; auto-emit of the required card-1 `timeline` companion is derived from composition.

#### Scenario: Creating Project auto-creates Timeline

- **WHEN** `entity.create(type="project", id="200", slug="example")` is called
- **THEN** `Projects/200-example/README.md` is created
- **AND** `Projects/200-example/timeline.md` is created from the timeline template

### Requirement: Research type structurally matches Project

The system SHALL register the `research` type with: `file_pattern="Researches/{id}-{slug}/readme.md"`, `required_relations=[{name: "timeline", type: "timeline", cardinality: "1"}]`, `allowed_relations` similar to project (adr, artifact, scoping_doc). The `research` type SHALL NOT declare `on_create_emit`; auto-emit of the required card-1 `timeline` companion is derived from composition.

#### Scenario: Research lower-case filename

- **WHEN** `entity.create(type="research", id="139", slug="test")` is called
- **THEN** the file is created at `Researches/139-test/readme.md` (lower-case to match Robin's existing convention)

#### Scenario: Research auto-creates Timeline from composition

- **WHEN** `entity.create(type="research", id="141", slug="example")` is called
- **THEN** `Researches/141-example/readme.md` is created
- **AND** `Researches/141-example/timeline.md` is created from the timeline template

### Requirement: Timeline, Artifact, ScopingDoc patterns

The system SHALL register:
- `timeline` with `file_pattern="{parent_path}/timeline.md"`. `timeline` SHALL NOT declare `cardinality_per_instance_per_parent` or a child-side parent relation; the "one timeline per parent" constraint is expressed by each parent's required card-1 `timeline` composition and enforced by the child-create referential check.
- `artifact` with `file_pattern="{parent_path}/artifacts/{slug}.md"`, declaring `projection: {source_role: source}`. Its markdown body is projected asynchronously from a source attachment (attachment-projection); it does NOT carry a `conversion` frontmatter block.
- `scoping_doc` with `file_pattern="{parent_path}/scoping/{slug}.md"`. `scoping_doc` SHALL NOT declare a child-side required parent relation; its valid parents (`project`, `research`) are derived from composition.

#### Scenario: Timeline cardinality enforced per project

- **GIVEN** project P136 already has a `timeline.md`
- **WHEN** a second `entity.create(type="timeline", parent="P136")` is attempted
- **THEN** the call fails with reason `cardinality_per_parent_exceeded`

#### Scenario: artifacts is a card-n grouping folder

- **GIVEN** `artifact` has composition maximum greater than 1 under its parents
- **WHEN** the first `artifact` is created under a project
- **THEN** it is written under `{parent_path}/artifacts/` and the folder materializes

### Requirement: Every shipped type declares a when_to_use trigger

Each of the 9 bootstrap types SHALL declare a non-empty `when_to_use` trigger — a one-line description of when an agent should reach for that type — so the shipped ontology passes the meta-schema's `when_to_use` requirement and `intro` can present a type menu.

#### Scenario: All shipped types carry a when_to_use trigger

- **WHEN** a fresh a2kay instance is initialized
- **THEN** every one of the 9 shipped types has a non-empty `when_to_use` string
- **AND** the shipped ontology loads clean (no missing-`when_to_use` finding)
