# bootstrap-ontology Specification

## Purpose
The foundational types a vault has before anyone registers anything — project, research, person, note, and the structural children (timeline, artifact, scoping_doc, decision, signal, purchase_list) that hang off them. It exists so a fresh vault is immediately usable rather than empty, and so an agent meeting the vault has a shared vocabulary with a `when_to_use` trigger on every type. Everything here is a default: the bootstrap is overridable per vault.

## Requirements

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

### Requirement: Person type sits in People

The system SHALL register the kernel `person` type with:
`file_pattern="People/{slug}.md"`, an optional `id` field, and no bootstrapped `profile`
relation (profile is not a kernel kind). The `k` pack MAY override `person` to add the
`profile` relation and the `{id}-{slug}` convention.

#### Scenario: Person creation lands under People

- **WHEN** `entity.create(type="person", slug="morgan", frontmatter={"title": "Morgan"})` is called
- **THEN** the file is created at `People/morgan.md`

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

The system SHALL ship 10 foundational entity types with the a2kay package, packaged as bootstrap YAML files under `a2kay/bootstrap/ontology/`: `note`, `project`, `research`, `decision`, `scoping_doc`, `timeline`, `artifact`, `source`, `person`, `profile`. Each type ships with schema, `file_pattern`, and an explicit `shape` (`leaf` or `container`) that agrees with its `file_pattern` so no shape is inferred at runtime and no `schema_shape_mismatch` finding is raised on the shipped ontology.

#### Scenario: All 10 types registered after bootstrap

- **WHEN** a fresh a2kay instance is initialized
- **THEN** `ontology.list()` returns exactly these 10 types: `note`, `project`, `research`, `decision`, `scoping_doc`, `timeline`, `artifact`, `source`, `person`, `profile`

#### Scenario: Every shipped type declares a shape consistent with its pattern

- **WHEN** a fresh a2kay instance is initialized and `validate_vault` runs
- **THEN** every shipped type has an explicit `shape` declared
- **AND** no `schema_shape_mismatch` finding is reported for any shipped type

### Requirement: Kernel pack manifest lists the new kinds

The kernel `pack.yml` `kinds:` list SHALL include `signal` and `purchase_list`. Neither requires its own entry in the `k` pack's `kinds:` list, since `k` does not override either kind's ontology file and inherits both via the `extends: kernel` chain.

#### Scenario: k-pack vault has signal and purchase_list available

- **GIVEN** a vault initialized with the `k` pack
- **WHEN** the ontology is loaded
- **THEN** `signal` and `purchase_list` are both registered kinds, using the kernel's unmodified `signal.yml`/`purchase_list.yml`

### Requirement: Decision type nested under Project or Research

The system SHALL register the `decision` type (formerly named `adr`) with: `file_pattern="{parent_path}/decisions/{n:04}-{slug}.md"` where `{parent_path}` resolves from the parent context at creation. The `decision` type SHALL NOT declare a child-side required parent relation; its valid parents (`project`, `research`) are derived from the parents whose composition includes `decision`. Filenames pad `n` to 4 digits. Unlike its predecessor `adr`, `decision` is domain-agnostic — it records a choice made and its consequences in any subject area (a research protocol, an operational choice), not specifically a software-architecture decision.

#### Scenario: Decision slot under Project

- **GIVEN** project P136 exists at `Projects/136-a2kay/`
- **WHEN** `entity.create(type="decision", parent="P136", n=14, slug="example")` is called
- **THEN** the file is created at `Projects/136-a2kay/decisions/0014-example.md`

#### Scenario: Decision valid parents derived from composition

- **WHEN** the system resolves which types may parent a `decision`
- **THEN** it returns `project` and `research` (the types whose composition includes `decision`), without `decision` declaring a parent relation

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

### Requirement: Date-derived placeholders read a date prefix

The `{yyyy}` and `{mm}` placeholders SHALL be derived from a `YYYY-MM-DD` **prefix** of the
entity's slug or id, where the prefix is followed by a separator or the end of the string,
rather than from an id that is exactly `YYYY-MM-DD`.

This lets a dated identity carrying more than the date — a recording's UTC start instant —
thread into a dated folder, while every id that is exactly a date continues to resolve
identically.

#### Scenario: An instant-identified entity threads into its month

- **GIVEN** a type whose pattern declares `{yyyy}/{mm}` and an id of `2026-08-20_16-30-33Z`
- **WHEN** its path is resolved
- **THEN** `yyyy` is `2026` and `mm` is `08`

#### Scenario: A date-only id is unchanged

- **GIVEN** a `journal` whose id is `2026-08-20`
- **WHEN** its path is resolved
- **THEN** it resolves exactly as it did before this change

#### Scenario: A near-miss does not derive

- **GIVEN** an id of `2026-08-201`
- **WHEN** its path is resolved
- **THEN** no `yyyy`/`mm` is derived from it

### Requirement: A project says where it came from and what research it used

The kernel and k packs' `project` and the kernel's `stage` SHALL declare `research`
(`set[link[research]]`). The k pack's `project`, where `company` exists, SHALL also declare
`origin` (`link[company|person]`: who brought it) and `client` (`link[company]`: who it is for,
when that differs). A project with no `origin` is the owner's own.

#### Scenario: A presale brought by a company for a client

- **WHEN** a project is written with `origin: "[[company/59|Acme Consulting]]"` and `client: "[[company/85|Stark Assurance]]"`
- **THEN** it validates, and the graph has an `origin` edge to company/59 and a `client` edge to company/85

#### Scenario: Research used in one stage is a backlink on the research

- **GIVEN** a stage with `research: ["[[research/152|Agent harnesses]]"]`
- **WHEN** backlinks of research/152 are listed
- **THEN** the stage is among them

### Requirement: A person's employment keeps its history

The k pack's `person` SHALL declare `employment: set[employment]`, where `employment` is a k-pack
inline kind (`key: company`) with `id`, `company` (`link[company]`, required), `role` (string),
`since` and `until` (strings, an ISO date or month). An item with no `until` is current employment.

#### Scenario: Current and past employers

- **GIVEN** a person with two `employment` items, one with `until: 2025-11` and one without
- **WHEN** the person is indexed
- **THEN** both companies are linked from the person, and the item without `until` is the current one

### Requirement: The kernel ships the v2 kind set

The kernel pack SHALL ship `source`, `call`, `artifact`, `signal`, `claim`, `option`, `decision`, `question`, `probe`, `list`, `list_item`, `capture`, `journal`, `project`, `research`, `person` and `company`, each with a `when_to_use` rule that names the neighbour it must not be confused with. It SHALL NOT ship `statement`, `scoping_doc`, `note`, `timeline`, `stage`, `purchase_list` or `dropped_file`.

#### Scenario: Removed kinds are absent
- **GIVEN** a vault installed with the kernel pack
- **WHEN** the ontology loads
- **THEN** none of `statement`, `scoping_doc`, `note`, `timeline`, `stage`, `purchase_list`, `dropped_file` is a kind

### Requirement: A project has a horizon

`project` SHALL declare `horizon` (enum `ongoing | bounded`, default `bounded`), `part_of` (`link[project]`) and `stakeholders` (`list[object]` with `person` (`link[person]`) and `role` (string)). An ongoing project SHALL NOT take the status `done`.

#### Scenario: An ongoing project cannot be done
- **WHEN** a project with `horizon: ongoing` is updated to `status: done`
- **THEN** the write is refused with reason `invalid_status`

#### Scenario: A bounded project inside an ongoing one
- **WHEN** a project "Apartment move" is created with `part_of: "[[project/135]]"`
- **THEN** project 135 lists it among its backlinks

### Requirement: A person may carry a relationship block

`person` SHALL accept an optional `relationship` object with `status`, `trust` and `influences` (`set[link[person|company]]`).

#### Scenario: Relationship recorded
- **WHEN** a person is created with `relationship: {status: active, trust: high}`
- **THEN** the write succeeds and the relationship is returned on read

### Requirement: A decision exists only when made

`decision` SHALL declare `status` (enum `accepted | superseded | reversed`, default `accepted`), `evidence` (`set[link[claim]]`: the claims it rests on), `chooses` and `refuses` (`set[link[option]]`), `consequences` (string), `revisit_trigger` (string), `executed_by` (`set[link[list_item]]`) and `superseded_by` (`link[decision]`). It SHALL NOT declare `based_on`. A superseded decision SHALL carry `superseded_by`.

#### Scenario: Proposed is not a decision status
- **WHEN** a decision is created with `status: proposed`
- **THEN** the write is refused with reason `invalid_status`

#### Scenario: A decision rests on claims in evidence
- **WHEN** a decision is created with `evidence: ["[[claim/42]]"]`
- **THEN** the write succeeds and claim 42 lists the decision among its backlinks
- **AND** a decision created with `based_on` is refused with reason `undeclared_field`

### Requirement: A call links the people, companies and projects it involved

The bundled `call` kind SHALL declare `people` as `set[link[person]]`, `companies` as
`set[link[company]]` and `projects` as `set[link[project]]`, so each value is an edge whose
`edge_type` is the field name. `participants` SHALL be `set[string]`: the speaker labels the
transcript carries, never a link.

#### Scenario: A person linked from a call has the call as a backlink

- **GIVEN** a person `Robin Vale` and a call whose `people` holds `[[person/1|Robin Vale]]`
- **WHEN** the call is indexed
- **THEN** the call has an outgoing edge of type `people` to the person
- **AND** the person's backlinks include the call

#### Scenario: Speaker labels stay text

- **WHEN** a call is written with `participants: ["Speaker 1", "Robin"]`
- **THEN** the write is accepted and no edge is made from `participants`

### Requirement: The bundled kinds keep their domain time

The bundled `call` (`recorded_at`), `capture` (`arrived_at`), `decision`, `journal`, `signal`
and `list_item` (`date`) and `source` (`date`, `fetched`) kinds SHALL declare `time:`.

#### Scenario: Each bundled time key is present

- **WHEN** the kernel pack is loaded
- **THEN** each of those kinds declares the `time:` field(s) named above

### Requirement: A research is a question and its findings

The bundled `research` kinds (kernel and k) SHALL declare `horizon` (`bounded | ongoing`, as on a
project: an ongoing research has no done status) and `status` with the values `open`, `concluded`
and `dropped`, in the classes `open: [open]` and `done: [concluded, dropped]`. They SHALL NOT declare
`verdict` or `tags`. Their guidance SHALL say that the body opens with `## Findings` (a list of
insights, each linking a claim when one exists), then `## Question` (what the research is after and
where its edges are, since the title may name only a topic); that findings that could be wrong are
claims under the research; and that a cited document is one `source`.

#### Scenario: An ongoing research filters as open

- **GIVEN** a research with `horizon: ongoing` and `status: open`
- **WHEN** `find(type="research", where={"status": "@open"})` runs
- **THEN** the research is in the rows

#### Scenario: A verdict is no longer a field

- **WHEN** a research is created with `verdict: "Use the small one."` on a vault built from the kernel pack
- **THEN** the write is refused with `undeclared_field` naming `verdict`

### Requirement: A project carries its tags

The bundled `project` kinds SHALL declare `tags: set[string]`.

#### Scenario: Tags are a field, not extra

- **WHEN** a project is created with `tags: [pilot]`
- **THEN** the write is accepted with no `undeclared_field` finding

### Requirement: A reasoning part shows its status in a find row

The bundled `claim`, `question`, `option` and `probe` kinds SHALL declare `summary: [status]`, so
`find(parent=<research or project>, type=<kind>)` lists every part with its title and status in
one call. The `claim` guidance SHALL say that a claim's title states the claim and its scope in one
sentence, and that a paper yields only the claims we reason with, each pointing at the paper's one
`source`.

#### Scenario: A research's claims and their status in one call

- **GIVEN** a research with an open claim and a supported claim
- **WHEN** `find(parent=<the research>, type="claim")` runs
- **THEN** each row carries the claim's title and its `status`

### Requirement: A person may say where they are

The kernel `person` SHALL declare an optional `location` (string).

#### Scenario: Location recorded
- **WHEN** a person is created with `location: "Lisbon"`
- **THEN** the write succeeds and raises no validation finding

### Requirement: A call keeps its calendar event

The kernel `call` kind SHALL declare `event_title` and `organiser` (strings, as the invite named
them). The event's attendees SHALL go into `participants` (`set[string]`, plain names, never links);
`people` keeps the matched persons.

#### Scenario: A call from an invite
- **WHEN** a call is created with `event_title`, `organiser` and two `participants`
- **THEN** a read returns them as written

### Requirement: A decision says who decided

The kernel `decision` kind SHALL declare `decided_by` as a required `link[person]`, with no default: a choice
nobody has made yet is an option or a question. The values `owner` and `session` SHALL be refused with a hint to
link a person or file an option. A decision row's summary SHALL show it. A vault migration (`a2kay init`) links
`decided_by: owner` to the owner's person (`owner:` in `.a2kay/config.yml`, else the one person titled as the
profile) and lists the decisions deciding by `session`, or by no one, for review.

#### Scenario: A decision names a person
- **WHEN** a decision is created with `decided_by: person/robin`
- **THEN** a read shows the person, and the person's read lists the decision as an incoming `decided_by` link

#### Scenario: The owner is no one to name
- **WHEN** a decision is created with `decided_by: owner`
- **THEN** it is refused with `invalid_value`, naming the way to file the choice as an option
