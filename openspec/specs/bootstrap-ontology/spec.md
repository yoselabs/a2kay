# bootstrap-ontology Specification

## Purpose
The foundational types a vault has before anyone registers anything — project, research, person, note, and the structural children (timeline, artifact, scoping_doc, decision, signal, purchase_list) that hang off them. It exists so a fresh vault is immediately usable rather than empty, and so an agent meeting the vault has a shared vocabulary with a `when_to_use` trigger on every type. Everything here is a default: the bootstrap is overridable per vault.

## Requirements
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

### Requirement: Person type sits in People

The system SHALL register the kernel `person` type with:
`file_pattern="People/{slug}.md"`, an optional `id` field, and no bootstrapped `profile`
relation (profile is not a kernel kind). The `k` pack MAY override `person` to add the
`profile` relation and the `{id}-{slug}` convention.

#### Scenario: Person creation lands under People

- **WHEN** `entity.create(type="person", slug="morgan", frontmatter={"title": "Morgan"})` is called
- **THEN** the file is created at `People/morgan.md`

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

### Requirement: Foundational types ship with the package

The system SHALL ship 10 foundational entity types with the a2kay package, packaged as bootstrap YAML files under `a2kay/bootstrap/ontology/`: `note`, `project`, `research`, `decision`, `scoping_doc`, `timeline`, `artifact`, `source`, `person`, `profile`. Each type ships with schema, template, `file_pattern`, and an explicit `shape` (`leaf` or `container`) that agrees with its `file_pattern` so no shape is inferred at runtime and no `schema_shape_mismatch` finding is raised on the shipped ontology.

#### Scenario: All 10 types registered after bootstrap

- **WHEN** a fresh a2kay instance is initialized
- **THEN** `ontology.list()` returns exactly these 10 types: `note`, `project`, `research`, `decision`, `scoping_doc`, `timeline`, `artifact`, `source`, `person`, `profile`

#### Scenario: Every shipped type declares a shape consistent with its pattern

- **WHEN** a fresh a2kay instance is initialized and `validate_vault` runs
- **THEN** every shipped type has an explicit `shape` declared
- **AND** no `schema_shape_mismatch` finding is reported for any shipped type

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

### Requirement: Project and Research allow Signal and PurchaseList children

The kernel `project` and `research` types SHALL each gain `allowed_relations` entries `{name: "signal", type: "signal", cardinality: "0..n"}` and `{name: "purchase_list", type: "purchase_list", cardinality: "0..n"}`, in addition to their existing `decision` and `artifact` relations. The `k` pack's overriding `project.yml`/`research.yml` (which fully replace the kernel files for the `{id}-{slug}` numbering convention) SHALL carry the same two additions, so vaults running the `k` pack gain the relations too — a same-named ontology file in a derived pack replaces the base pack's file wholesale rather than merging, so the kernel-only addition would not otherwise propagate.

#### Scenario: Kernel research accepts a signal child

- **GIVEN** a kernel-only vault with research R121
- **WHEN** `entity.create(type="signal", parent="R121", slug="example")` is called
- **THEN** the signal is created without a `required_relation`/composition violation

#### Scenario: K-pack project accepts a purchase_list child

- **GIVEN** a vault initialized with the `k` pack, with project P148
- **WHEN** `entity.create(type="purchase_list", parent="P148", slug="example")` is called
- **THEN** the purchase list is created without a composition violation

### Requirement: Kernel pack manifest lists the new kinds

The kernel `pack.yml` `kinds:` list SHALL include `signal` and `purchase_list`. Neither requires its own entry in the `k` pack's `kinds:` list, since `k` does not override either kind's ontology file and inherits both via the `extends: kernel` chain.

#### Scenario: k-pack vault has signal and purchase_list available

- **GIVEN** a vault initialized with the `k` pack
- **WHEN** the ontology is loaded
- **THEN** `signal` and `purchase_list` are both registered kinds, using the kernel's unmodified `signal.yml`/`purchase_list.yml`

### Requirement: Timeline template seeds a dated log entry

The shipped `timeline` template SHALL seed a **dated** first log entry from the timeline's
`created` timestamp, rather than a static undated stub. The template body SHALL render a log entry
of the form `- <created> — Created.` where `<created>` is substituted from the render context, so a
freshly created container's timeline records when it began instead of reading as empty scaffold.
The template remains a valid `timeline`-typed entity (frontmatter `type: timeline`, a `## Log`
section).

#### Scenario: A created timeline carries a dated entry

- **GIVEN** the `timeline` kind ships its template and a container is created at a known time
- **WHEN** the container's companion `timeline.md` is rendered from the template
- **THEN** its body contains a `## Log` section with a single entry naming the container's
  `created` date (not a bare `- Created.` stub)

### Requirement: Decision type nested under Project or Research

The system SHALL register the `decision` type (formerly named `adr`) with: `file_pattern="{parent_path}/decisions/{n:04}-{slug}.md"` where `{parent_path}` resolves from the parent context at creation. The `decision` type SHALL NOT declare a child-side required parent relation; its valid parents (`project`, `research`) are derived from the parents whose composition includes `decision`. Filenames pad `n` to 4 digits. Unlike its predecessor `adr`, `decision` is domain-agnostic — it records a choice made and its consequences in any subject area (a research protocol, an operational choice), not specifically a software-architecture decision.

#### Scenario: Decision slot under Project

- **GIVEN** project P136 exists at `Projects/136-a2kay/`
- **WHEN** `entity.create(type="decision", parent="P136", n=14, slug="example")` is called
- **THEN** the file is created at `Projects/136-a2kay/decisions/0014-example.md`

#### Scenario: Decision valid parents derived from composition

- **WHEN** the system resolves which types may parent a `decision`
- **THEN** it returns `project` and `research` (the types whose composition includes `decision`), without `decision` declaring a parent relation

