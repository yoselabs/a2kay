## MODIFIED Requirements

### Requirement: Project type requires Timeline

The system SHALL register the kernel `project` type with:
`file_pattern="Projects/{slug}/README.md"`, an **optional** `id` field (not required), and
`children: {timeline: "1", decision: "0..n", artifact: "0..n"}`.
The kernel `project` type SHALL NOT reference `scoping_doc` (a `k`-pack kind) and SHALL
NOT require an `id` prefix in its path. The `k` pack overrides `project` to restore
`file_pattern="Projects/{id}-{slug}/README.md"`, required `id`, and the `scoping_doc`
child (`scoping_doc: "0..n"`). The `project` type SHALL NOT declare `on_create_emit`; auto-emit of
the `timeline` child at cardinality `"1"` is derived from composition.

#### Scenario: Kernel Project needs no id

- **WHEN** `entity.create(type="project", slug="example")` is called on a kernel-only vault
- **THEN** `Projects/example/README.md` is created
- **AND** `Projects/example/timeline.md` is created

#### Scenario: Creating Project auto-creates Timeline

- **WHEN** `entity.create(type="project", slug="example")` is called
- **THEN** the project README and a sibling `timeline.md` are both created

### Requirement: Research type structurally matches Project

The system SHALL register the kernel `research` type with:
`file_pattern="Researches/{slug}/README.md"`, an **optional** `id` field, and
`children: {timeline: "1", decision: "0..n", artifact: "0..n"}` (no `scoping_doc`).
The `k` pack overrides `research` to restore `file_pattern="Researches/{id}-{slug}/readme.md"`
(lower-case `readme.md`, Robin's convention), required `id`, and the `scoping_doc`
child (`scoping_doc: "0..n"`). The `research` type SHALL NOT declare `on_create_emit`; the
`timeline` child at cardinality `"1"` is derived from composition.

#### Scenario: Kernel Research needs no id and uses README casing

- **WHEN** `entity.create(type="research", slug="example")` is called on a kernel-only vault
- **THEN** the file is created at `Researches/example/README.md`
- **AND** `Researches/example/timeline.md` is created

#### Scenario: K-pack Research restores the Robin convention

- **GIVEN** a vault initialized with the `k` pack
- **WHEN** `entity.create(type="research", id="139", slug="test")` is called
- **THEN** the file is created at `Researches/139-test/readme.md`

### Requirement: Foundational types ship with the package

The system SHALL ship 10 foundational entity types with the a2kay package, packaged as bootstrap YAML files under `a2kay/bootstrap/ontology/`: `note`, `project`, `research`, `decision`, `scoping_doc`, `timeline`, `artifact`, `source`, `person`, `profile`. Each type ships with schema, `file_pattern`, and an explicit `shape` (`leaf` or `container`) that agrees with its `file_pattern` so no shape is inferred at runtime and no `schema_shape_mismatch` finding is raised on the shipped ontology.

#### Scenario: All 10 types registered after bootstrap

- **WHEN** a fresh a2kay instance is initialized
- **THEN** `ontology.list()` returns exactly these 10 types: `note`, `project`, `research`, `decision`, `scoping_doc`, `timeline`, `artifact`, `source`, `person`, `profile`

#### Scenario: Every shipped type declares a shape consistent with its pattern

- **WHEN** a fresh a2kay instance is initialized and `validate_vault` runs
- **THEN** every shipped type has an explicit `shape` declared
- **AND** no `schema_shape_mismatch` finding is reported for any shipped type

## REMOVED Requirements

### Requirement: Timeline template seeds a dated log entry

**Reason**: There are no templates (kinds-without-templates). A new timeline starts with an empty body; its `created` stamp records when it began.

**Migration**: Nothing: an agent writes the first log entry like any other.
