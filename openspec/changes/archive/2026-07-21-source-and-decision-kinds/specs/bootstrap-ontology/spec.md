## RENAMED Requirements

- FROM: `### Requirement: ADR type nested under Project or Research`
- TO: `### Requirement: Decision type nested under Project or Research`

## MODIFIED Requirements

### Requirement: Project type requires Timeline

The system SHALL register the kernel `project` type with:
`file_pattern="Projects/{slug}/README.md"`, an **optional** `id` field (not required),
`required_relations=[{name: "timeline", type: "timeline", cardinality: "1"}]`, and
`allowed_relations=[{name: "decision", type: "decision", cardinality: "0..n"}, {name: "artifact", type: "artifact", cardinality: "0..n"}]`.
The kernel `project` type SHALL NOT reference `scoping_doc` (a `k`-pack kind) and SHALL
NOT require an `id` prefix in its path. The `k` pack overrides `project` to restore
`file_pattern="Projects/{id}-{slug}/README.md"`, required `id`, and the `scoping_doc`
allowed relation. The `project` type SHALL NOT declare `on_create_emit`; auto-emit of the
required card-1 `timeline` companion is derived from composition.

#### Scenario: Kernel Project needs no id

- **WHEN** `entity.create(type="project", slug="example")` is called on a kernel-only vault
- **THEN** `Projects/example/README.md` is created
- **AND** `Projects/example/timeline.md` is created from the timeline template

#### Scenario: Creating Project auto-creates Timeline

- **WHEN** `entity.create(type="project", slug="example")` is called
- **THEN** the project README and a sibling `timeline.md` are both created

### Requirement: Research type structurally matches Project

The system SHALL register the kernel `research` type with:
`file_pattern="Researches/{slug}/README.md"`, an **optional** `id` field,
`required_relations=[{name: "timeline", type: "timeline", cardinality: "1"}]`, and
`allowed_relations=[{name: "decision", ...}, {name: "artifact", ...}]` (no `scoping_doc`).
The `k` pack overrides `research` to restore `file_pattern="Researches/{id}-{slug}/readme.md"`
(lower-case `readme.md`, Robin's convention), required `id`, and the `scoping_doc`
allowed relation. The `research` type SHALL NOT declare `on_create_emit`; the card-1
`timeline` companion is derived from composition.

#### Scenario: Kernel Research needs no id and uses README casing

- **WHEN** `entity.create(type="research", slug="example")` is called on a kernel-only vault
- **THEN** the file is created at `Researches/example/README.md`
- **AND** `Researches/example/timeline.md` is created from the timeline template

#### Scenario: K-pack Research restores the Robin convention

- **GIVEN** a vault initialized with the `k` pack
- **WHEN** `entity.create(type="research", id="139", slug="test")` is called
- **THEN** the file is created at `Researches/139-test/readme.md`

### Requirement: Decision type nested under Project or Research

The system SHALL register the `decision` type (formerly named `adr`) with: `file_pattern="{parent_path}/decisions/{n:04}-{slug}.md"` where `{parent_path}` resolves from the parent context at creation. The `decision` type SHALL NOT declare a child-side required parent relation; its valid parents (`project`, `research`) are derived from the parents whose composition includes `decision`. Filenames pad `n` to 4 digits. Unlike its predecessor `adr`, `decision` is domain-agnostic — it records a choice made and its consequences in any subject area (a research protocol, an operational choice), not specifically a software-architecture decision.

#### Scenario: Decision slot under Project

- **GIVEN** project P136 exists at `Projects/136-a2kay/`
- **WHEN** `entity.create(type="decision", parent="P136", n=14, slug="example")` is called
- **THEN** the file is created at `Projects/136-a2kay/decisions/0014-example.md`

#### Scenario: Decision valid parents derived from composition

- **WHEN** the system resolves which types may parent a `decision`
- **THEN** it returns `project` and `research` (the types whose composition includes `decision`), without `decision` declaring a parent relation

### Requirement: Every shipped type declares a when_to_use trigger

Each of the 10 bootstrap types SHALL declare a non-empty `when_to_use` trigger — a one-line description of when an agent should reach for that type — so the shipped ontology passes the meta-schema's `when_to_use` requirement and `intro` can present a type menu.

#### Scenario: All shipped types carry a when_to_use trigger

- **WHEN** a fresh a2kay instance is initialized
- **THEN** every one of the 10 shipped types has a non-empty `when_to_use` string
- **AND** the shipped ontology loads clean (no missing-`when_to_use` finding)

### Requirement: Foundational types ship with the package

The system SHALL ship 10 foundational entity types with the a2kay package, packaged as bootstrap YAML files under `a2kay/bootstrap/ontology/`: `note`, `project`, `research`, `decision`, `scoping_doc`, `timeline`, `artifact`, `source`, `person`, `profile`. Each type ships with schema, template, `file_pattern`, and an explicit `shape` (`leaf` or `container`) that agrees with its `file_pattern` so no shape is inferred at runtime and no `schema_shape_mismatch` finding is raised on the shipped ontology.

#### Scenario: All 10 types registered after bootstrap

- **WHEN** a fresh a2kay instance is initialized
- **THEN** `ontology.list()` returns exactly these 10 types: `note`, `project`, `research`, `decision`, `scoping_doc`, `timeline`, `artifact`, `source`, `person`, `profile`

#### Scenario: Every shipped type declares a shape consistent with its pattern

- **WHEN** a fresh a2kay instance is initialized and `validate_vault` runs
- **THEN** every shipped type has an explicit `shape` declared
- **AND** no `schema_shape_mismatch` finding is reported for any shipped type
