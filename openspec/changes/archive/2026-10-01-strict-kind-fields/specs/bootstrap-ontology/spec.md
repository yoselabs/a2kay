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
- **AND** `Projects/example/timeline.md` is created from the timeline template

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
- **AND** `Researches/example/timeline.md` is created from the timeline template

#### Scenario: K-pack Research restores the Robin convention

- **GIVEN** a vault initialized with the `k` pack
- **WHEN** `entity.create(type="research", id="139", slug="test")` is called
- **THEN** the file is created at `Researches/139-test/readme.md`

### Requirement: Timeline, Artifact, ScopingDoc patterns

The system SHALL register:
- `timeline` with `file_pattern="{parent_path}/timeline.md"`. `timeline` SHALL NOT declare `cardinality_per_instance_per_parent` or a child-side parent link; the "one timeline per parent" constraint is expressed by each parent's `children:` entry `timeline: "1"` and enforced by the child-create referential check.
- `artifact` with `file_pattern="{parent_path}/artifacts/{slug}.md"`, declaring `projection: {source_role: source}`. Its markdown body is projected asynchronously from a source attachment (attachment-projection); it does NOT carry a `conversion` frontmatter block.
- `scoping_doc` with `file_pattern="{parent_path}/scoping/{slug}.md"`. `scoping_doc` SHALL NOT declare a child-side required parent link; its valid parents (`project`, `research`) are derived from composition.

#### Scenario: Timeline cardinality enforced per project

- **GIVEN** project P136 already has a `timeline.md`
- **WHEN** a second `entity.create(type="timeline", parent="P136")` is attempted
- **THEN** the call fails with reason `cardinality_per_parent_exceeded`

#### Scenario: artifacts is a card-n grouping folder

- **GIVEN** `artifact` has composition maximum greater than 1 under its parents
- **WHEN** the first `artifact` is created under a project
- **THEN** it is written under `{parent_path}/artifacts/` and the folder materializes

### Requirement: Project and Research allow Signal and PurchaseList children

The kernel `project` and `research` types SHALL each gain `children:` entries `signal: "0..n"` and `purchase_list: "0..n"`, in addition to their existing `decision` and `artifact` children. The `k` pack's overriding `project.yml`/`research.yml` (which fully replace the kernel files for the `{id}-{slug}` numbering convention) SHALL carry the same two additions, so vaults running the `k` pack gain the children too — a same-named ontology file in a derived pack replaces the base pack's file wholesale rather than merging, so the kernel-only addition would not otherwise propagate.

#### Scenario: Kernel research accepts a signal child

- **GIVEN** a kernel-only vault with research R121
- **WHEN** `entity.create(type="signal", parent="R121", slug="example")` is called
- **THEN** the signal is created without a `required_relation`/composition violation

#### Scenario: K-pack project accepts a purchase_list child

- **GIVEN** a vault initialized with the `k` pack, with project P148
- **WHEN** `entity.create(type="purchase_list", parent="P148", slug="example")` is called
- **THEN** the purchase list is created without a composition violation

### Requirement: The kernel describes a recorded conversation

The kernel pack SHALL ship a top-level `call` kind for one recorded conversation, so a
recording can be retained as a fact independently of any project it touches.

`call` SHALL be a leaf whose `file_pattern` is `Calls/{yyyy}/{mm}/{slug}.md`, the slug being
the recording's UTC start instant. Identity is therefore the instant, so re-importing the
same recording resolves to the same entity rather than minting a second one.

`call` SHALL declare `body: expected` — the transcript is the type's content, and an empty
body means a stub.

`call` SHALL declare `supports_statements`, so a claim made during a call carries
`attributed_to` and can be cited as `evidence` by an entity that reads it.

A `call` SHALL refer to projects, people and companies through plain reference fields,
never through `children:`. A `children:` entry is composition — it would assert
that the referenced entity is a *child* of the call — whereas a call refers to a subject
it does not contain.

#### Scenario: A call with no project is still a whole entity

- **GIVEN** a `call` whose frontmatter names no project
- **WHEN** it is created and validated
- **THEN** it is valid, and its path is derived from its own date rather than a parent's

#### Scenario: The transcript is the content

- **GIVEN** a `call` created with an empty body
- **WHEN** it is validated
- **THEN** a `body_policy` finding reports the missing transcript

#### Scenario: A referenced project is not a child

- **GIVEN** the kernel `call` schema
- **WHEN** its composition is read
- **THEN** it is empty — no type is a child of a call
