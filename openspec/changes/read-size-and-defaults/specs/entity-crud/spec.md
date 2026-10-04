## MODIFIED Requirements

### Requirement: Read returns frontmatter, body, and resolved relations

The system SHALL, on `entity.read(type, id)`, return the entity's frontmatter (its effective fields: see "A read shows a kind's defaults"), body (within a budget: see "A long body reads as its lead and an outline"), file path, resolved relations (the entities linking to it and the entities it links to, from the graph index, each listed once however many edges join the pair, within the limits of "A read lists at most twenty links each way"), and a `version` content-hash token (per the optimistic-concurrency capability) usable as an `if_version` precondition on subsequent writes. Missing entities return a typed `not_found` error.

#### Scenario: Read includes backlinks

- **GIVEN** entity `(type="project", id="136")` exists and entity `(type="adr", id="0001")` has frontmatter `project: 136`
- **WHEN** `entity.read(type="project", id="136")` is called
- **THEN** the response includes a backlinks list containing the ADR

#### Scenario: Read of missing entity returns typed error

- **WHEN** `entity.read(type="project", id="nonexistent")` is called
- **THEN** the call returns an error with reason `not_found`

#### Scenario: A neighbour joined by two edges is listed once

- **GIVEN** a decision nested under `project/136` whose body also mentions `[[project/136]]`
- **WHEN** `entity.read(type="project", id="136")` and the decision's read are called
- **THEN** the project's backlinks list the decision once
- **AND** the decision's outgoing list names `project/136` once

## ADDED Requirements

### Requirement: A read lists at most twenty links each way

`entity.read` SHALL list in `backlinks` the distinct entities linking to it and in `outgoing`
the distinct entities it links to, sorted by ref, at most 20 each. A source whose only edge
into the entity is `contained_in` (a child) SHALL NOT be listed; a child that also links to
its parent another way SHALL be listed. Whenever a list is incomplete — a child left out or a
cap reached — the read SHALL carry `link_counts`: the number of distinct linked entities per
`in:<type>:<edge_type>` and `out:<type>:<edge_type>`, over every link. When both lists are
complete, `link_counts` SHALL be absent.

#### Scenario: Children are counted, not listed

- **GIVEN** project `1` with 25 child decisions and one project that mentions it
- **WHEN** `entity.read(type="project", id="1")` is called
- **THEN** `backlinks` is exactly the mentioning project
- **AND** `link_counts["in:decision:contained_in"]` is 25

#### Scenario: Backlinks are capped and counted

- **GIVEN** project `1` mentioned by 23 other projects
- **WHEN** it is read
- **THEN** `backlinks` lists 20 distinct refs in sorted order
- **AND** the `in:project:*` counts sum to 23

#### Scenario: A complete read carries no counts

- **GIVEN** project `1` mentioned by one project and with no children
- **WHEN** it is read
- **THEN** `backlinks` lists that project and `link_counts` is absent

#### Scenario: A child still lists its parent

- **WHEN** a decision nested under project `1` is read
- **THEN** its `outgoing` is `project/1`

### Requirement: A long body reads as its lead and an outline

`entity.read` SHALL return a body of at most 24,000 characters whole. A longer body SHALL be
returned as its lead (the text before its first section; for a body that is one top heading
over sections, that heading's line) with `outline`, one `{id, heading, level, chars}` per
section, and `meta.truncated: true`. A body with too few headings SHALL be split at blank
lines into parts whose ids are `lines:A-B`. `entity.read(..., section=<id>)` SHALL return that
section, itself budgeted the same way; `section="*"` SHALL return the whole body. Section ids
SHALL be the same in every outline: those of the whole body, deduplicated in document order.
An unknown id SHALL be refused with reason `unknown_section` and up to 20 valid ids as a hint.

#### Scenario: A short body comes back whole

- **WHEN** an entity whose body is `Short.` is read
- **THEN** `body` is `Short.`, `outline` is absent and `meta` has no `truncated`

#### Scenario: A long body is its lead and an outline

- **GIVEN** a project whose body is `# Big` over 40 sections of 1,000 characters
- **WHEN** it is read
- **THEN** `body` starts with `# Big` and is under 100 characters
- **AND** `outline` lists the 40 sections, `part-0` first, and `meta.truncated` is true

#### Scenario: One section by its id

- **WHEN** the same project is read with `section="part-7"`
- **THEN** `body` starts with `## Part 7` and does not contain `## Part 8`

#### Scenario: A section's outline names ids as the whole body does

- **GIVEN** a long body with `### Notes` under `## A` and again under `## B`
- **WHEN** section `b` is read
- **THEN** its outline names the second `Notes` as `notes-2`, and reading `notes-2` returns it

#### Scenario: An unknown section is refused with a hint

- **WHEN** the project is read with `section="nope"`
- **THEN** it raises with `details.reason == "unknown_section"` and 20 ids in `details.hint`, `big` and `part-0` first

### Requirement: A read shows a kind's defaults, and sending them back writes nothing

`entity.read` SHALL return the effective fields: each field with a declared default that the
entity leaves out SHALL appear with its default value, and its name SHALL be listed in
`meta.defaulted`. An authored value SHALL NOT be listed, and absence SHALL be tested as
`lean_wire.is_empty` (so `0` and `false` are authored). The graph index SHALL record the same
effective values, from the same function. `entity.update` SHALL drop a field that is
defaulted on disk and sent with exactly its default value, so a read sent back unchanged still
writes nothing. A version conflict's `current` SHALL carry the effective fields too.

#### Scenario: A left-out default is shown and marked

- **GIVEN** a project created without `status` or `horizon`, whose kind defaults them to `scoping` and `bounded`
- **WHEN** it is read
- **THEN** `frontmatter.status` is `scoping`, `frontmatter.horizon` is `bounded`, and `meta.defaulted` is `["status", "horizon"]`

#### Scenario: An authored value is not marked

- **GIVEN** a project created with `status: active` and `horizon: ongoing`
- **WHEN** it is read
- **THEN** `meta` has no `defaulted`
