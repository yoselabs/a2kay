## MODIFIED Requirements

### Requirement: Project kind requires Timeline

The system SHALL register the `project` kind with: `file_pattern="Projects/{id}-{slug}/README.md"`, `required_relations=[{name: "timeline", kind: "timeline", cardinality: "1"}]`, `allowed_relations=[{name: "adr", kind: "adr", cardinality: "0..n"}, {name: "raw_signal", kind: "raw_signal", cardinality: "0..n"}, {name: "artifact", kind: "artifact", cardinality: "0..n"}, {name: "scoping_doc", kind: "scoping_doc", cardinality: "0..n"}]`. The `project` kind SHALL NOT declare `on_create_emit`; auto-emit of the required card-1 `timeline` companion is derived from composition.

#### Scenario: Creating Project auto-creates Timeline

- **WHEN** `entity.create(kind="project", id="200", slug="example")` is called
- **THEN** `Projects/200-example/README.md` is created
- **AND** `Projects/200-example/timeline.md` is created from the timeline template

### Requirement: Research kind structurally matches Project

The system SHALL register the `research` kind with: `file_pattern="Researches/{id}-{slug}/readme.md"`, `required_relations=[{name: "timeline", kind: "timeline", cardinality: "1"}]`, `allowed_relations` similar to project (adr, raw_signal, artifact, scoping_doc). The `research` kind SHALL NOT declare `on_create_emit`; auto-emit of the required card-1 `timeline` companion is derived from composition.

#### Scenario: Research lower-case filename

- **WHEN** `entity.create(kind="research", id="139", slug="test")` is called
- **THEN** the file is created at `Researches/139-test/readme.md` (lower-case to match Robin's existing convention)

#### Scenario: Research auto-creates Timeline from composition

- **WHEN** `entity.create(kind="research", id="141", slug="example")` is called
- **THEN** `Researches/141-example/readme.md` is created
- **AND** `Researches/141-example/timeline.md` is created from the timeline template

### Requirement: ADR kind nested under Project or Research

The system SHALL register the `adr` kind with: `file_pattern="{parent_path}/decisions/{n:04}-{slug}.md"` where `{parent_path}` resolves from the parent context at creation. The `adr` kind SHALL NOT declare a child-side required parent relation; its valid parents (`project`, `research`) are derived from the parents whose composition includes `adr`. Filenames pad `n` to 4 digits.

#### Scenario: ADR slot under Project

- **GIVEN** project P136 exists at `Projects/136-a2kay/`
- **WHEN** `entity.create(kind="adr", parent="P136", n=14, slug="example")` is called
- **THEN** the file is created at `Projects/136-a2kay/decisions/0014-example.md`

#### Scenario: ADR valid parents derived from composition

- **WHEN** the system resolves which kinds may parent an `adr`
- **THEN** it returns `project` and `research` (the kinds whose composition includes `adr`), without `adr` declaring a parent relation

### Requirement: Timeline, RawSignal, Artifact, ScopingDoc patterns

The system SHALL register:
- `timeline` with `file_pattern="{parent_path}/timeline.md"`. `timeline` SHALL NOT declare `cardinality_per_instance_per_parent` or a child-side parent relation; the "one timeline per parent" constraint is expressed by each parent's required card-1 `timeline` composition and enforced by the child-create referential check.
- `raw_signal` with `file_pattern="{parent_path}/raw-md/{slug}.md"`, schema requires `attachment` + `attachment_role: source` + `conversion` block
- `artifact` with `file_pattern="{parent_path}/artifacts-md/{slug}.md"`, schema requires `attachment` + `attachment_role: export` + `conversion` block
- `scoping_doc` with `file_pattern="{parent_path}/scoping/{slug}.md"`. `scoping_doc` SHALL NOT declare a child-side required parent relation; its valid parents (`project`, `research`) are derived from composition.

#### Scenario: Timeline cardinality enforced per project

- **GIVEN** project P136 already has a `timeline.md`
- **WHEN** a second `entity.create(kind="timeline", parent="P136")` is attempted
- **THEN** the call fails with reason `cardinality_per_parent_exceeded`

#### Scenario: raw-md and artifacts-md are card-n grouping folders

- **GIVEN** `raw_signal` and `artifact` have composition maximum greater than 1 under their parents
- **WHEN** the first `raw_signal` is created under a project
- **THEN** it is written under `{parent_path}/raw-md/` and the folder materializes
