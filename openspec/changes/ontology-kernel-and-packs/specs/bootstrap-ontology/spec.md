## MODIFIED Requirements

### Requirement: Project type requires Timeline

The system SHALL register the kernel `project` type with:
`file_pattern="Projects/{slug}/README.md"`, an **optional** `id` field (not required),
`required_relations=[{name: "timeline", type: "timeline", cardinality: "1"}]`, and
`allowed_relations=[{name: "adr", type: "adr", cardinality: "0..n"}, {name: "artifact", type: "artifact", cardinality: "0..n"}]`.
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
`allowed_relations=[{name: "adr", ...}, {name: "artifact", ...}]` (no `scoping_doc`).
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

## REMOVED Requirements

### Requirement: Profile type is a singleton with a kernel + distilled overlay shape

**Reason**: `profile` is no longer a bootstrapped ontology kind. The kernel ships without
it so the shipped default is universal; "who the user is" identity is not a browsable
content kind. The identity/`intro` plumbing (ADR 0016) is retained but decoupled — it
reads `Profile/me.md` by path, not by requiring a registered `profile` schema.

**Migration**: The `intro`/identity mechanism reads `Profile/me.md` by path and continues
to work on a kernel-only vault with a hand-written identity file (verified by a
kernel-only `intro` test). The `*.distilled.md` indexer-skip behavior is unchanged — it is
owned by the `distilled-overlay` capability, not by the profile kind. A vault that wants a
validated singleton `profile` kind (cardinality 1, `Profile/me.md`) installs the `k` pack,
which ships `profile` unchanged from today's definition.
