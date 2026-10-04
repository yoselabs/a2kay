## MODIFIED Requirements

### Requirement: Create entity resolves file pattern from schema

The system SHALL, on `entity.create(type, id?, slug?, frontmatter, body?)`, create the entity from its type, its identity, its parent, its fields and its body, resolve the storage location via the registered type's `file_pattern`, write the file atomically (tempfile + rename), invoke `on_create_emit` companions, resolve any pending references whose target id matches the new entity, and emit an audit log entry. When `id` is omitted and the type's `file_pattern` carries a numeric `{id}` or `{n}` placeholder, the system SHALL **auto-mint** the id as `max(existing numeric id for this type across the whole vault) + 1` (vault-global, never per-parent), minted inside the single-writer guard so no reservation is required, and SHALL return the minted id in the create result. There is no separate `next_id` verb.

A type whose `file_pattern` has no `{id}` or `{n}` placeholder is slug-named: its id is its name. For such a type, the verb's `slug` SHALL be taken as the id when no `id` is given, and when neither is given the id SHALL be minted as the slug of the entity's `title`. A create that supplies none of `id`, `slug` or `title` for a slug-named type SHALL fail with code `id_required`, `details.type` naming the type.

The `{n}` placeholder SHALL NOT be filled with the id. It is the entity's position among the files already in its target folder, filled as described in "A `{n}` is a position in the parent's folder".

#### Scenario: Project create produces folder + README + timeline

- **GIVEN** `project` type is registered with `file_pattern="Projects/{id:03}-{slug}/README.md"` and `on_create_emit=["timeline"]`
- **WHEN** `entity.create(type="project", id="137", frontmatter={"title": "Example"})` is called
- **THEN** the file `Projects/137-example/README.md` exists with the given fields and the project template body
- **AND** the file `Projects/137-example/timeline.md` exists with the timeline template
- **AND** the audit log records two create entries

#### Scenario: Create with id collision fails

- **GIVEN** an entity `(type="project", id="137")` already exists
- **WHEN** `entity.create(type="project", id="137", frontmatter={"title": "Other"})` is called
- **THEN** the call fails with code `id_exists` and `details.ref` naming `project/137`
- **AND** no file is written

#### Scenario: Create without an id auto-mints and returns it

- **GIVEN** the highest existing `project` numeric id in the vault is 141
- **WHEN** `entity.create(type="project", frontmatter={"title": "New Thing"})` is called with no `id`
- **THEN** the entity is created with id `142`
- **AND** the create result reports the minted id `142`

#### Scenario: Slug-only type is not auto-minted

- **GIVEN** `note` type with `file_pattern="Notes/{slug}.md"` (no numeric placeholder)
- **WHEN** `entity.create(type="note", slug="idea", frontmatter={"title": "Idea"})` is called
- **THEN** the note is created at `Notes/idea.md` with id `idea`, and no numeric id is minted

#### Scenario: A slug-named create with only a title mints its id from the title

- **GIVEN** `note` type with `file_pattern="Notes/{slug}.md"`
- **WHEN** `entity.create(type="note", frontmatter={"title": "Robin Vale Intro"})` is called with no `id` and no `slug`
- **THEN** the note is created with id `robin-vale-intro` at `Notes/robin-vale-intro.md`

#### Scenario: A slug-named create with nothing to name it by is refused

- **GIVEN** `note` type with `file_pattern="Notes/{slug}.md"`
- **WHEN** `entity.create(type="note", frontmatter={"status": "draft"})` is called with no `id`, `slug` or `title`
- **THEN** the call fails with code `id_required` and no file is written

### Requirement: Read returns frontmatter, body, and resolved relations

The system SHALL, on `entity.read(type, id)`, return the entity's frontmatter (its effective fields: see "A read shows a kind's defaults"), body (within a budget: see "A long body reads as its lead and an outline"), file path, resolved relations (the entities linking to it and the entities it links to, from the graph index, each listed once however many edges join the pair, within the limits of "A read lists at most twenty links each way"), and a `version` content-hash token (per the optimistic-concurrency capability) usable as an `if_version` precondition on subsequent writes. Missing entities return a typed `not_found` error; an entity whose file cannot be parsed returns `entity_unreadable`.

#### Scenario: Read includes backlinks

- **GIVEN** entity `(type="project", id="136")` exists and entity `(type="adr", id="0001")` has frontmatter `project: 136`
- **WHEN** `entity.read(type="project", id="136")` is called
- **THEN** the response includes a backlinks list containing the ADR

#### Scenario: Read of missing entity returns typed error

- **WHEN** `entity.read(type="project", id="nonexistent")` is called
- **THEN** the call returns an error with code `not_found`

#### Scenario: Read of an unparseable entity returns typed error

- **GIVEN** the file of `(type="project", id="136")` has an unclosed frontmatter fence
- **WHEN** `entity.read(type="project", id="136")` is called
- **THEN** the call returns an error with code `entity_unreadable`

#### Scenario: A neighbour joined by two edges is listed once

- **GIVEN** a decision nested under `project/136` whose body also mentions `[[project/136]]`
- **WHEN** `entity.read(type="project", id="136")` and the decision's read are called
- **THEN** the project's backlinks list the decision once
- **AND** the decision's outgoing list names `project/136` once

### Requirement: Update preserves untouched fields

The system SHALL, on `entity.update(type, id, version, frontmatter?, body?, force?)`, merge supplied frontmatter into existing frontmatter (keys not in the call are preserved; inline-item lists merge by key), replace the body only if `body` is supplied, and emit an audit log entry. Updates run through ValidationService and may produce warnings without blocking. `version` is enforced per the optimistic-concurrency capability (a stale token returns `version_conflict` carrying the current entity; `force` bypasses); the response includes the new post-write `version`. An existing file that cannot be parsed SHALL fail the update with `entity_unreadable` and SHALL NOT be overwritten.

#### Scenario: Partial frontmatter update preserves other keys

- **GIVEN** entity has frontmatter `{title: "X", status: "open", owner: "Robin"}`
- **WHEN** `entity.update(type="project", id="136", version=…, frontmatter={"status": "closed"})` is called
- **THEN** the file's frontmatter becomes `{title: "X", status: "closed", owner: "Robin"}`

#### Scenario: Update of an unparseable entity leaves the file alone

- **GIVEN** the file of `(type="project", id="136")` holds frontmatter that is not a YAML mapping
- **WHEN** `entity.update(type="project", id="136", version=…, frontmatter={"status": "closed"})` is called
- **THEN** the call fails with code `entity_unreadable`
- **AND** the file's bytes are unchanged

### Requirement: Delete refuses if required-relation incoming

The system SHALL, on `entity.delete(type, id, version?, force?)`, check whether the entity still contains children — entities that link to it and whose kind is listed in its kind's `children:`. If any do, the call fails with code `referenced_required`, `details.referrers` listing them, unless the caller passes `force=true`, which proceeds with deletion and surfaces all dangling references as warnings on next `graph.validate_vault`. When `version` is supplied it is enforced per the optimistic-concurrency capability before deletion.

#### Scenario: Delete blocked by required relation

- **GIVEN** a project P136 exists
- **AND** an ADR has frontmatter `project: P136` and is a child of P136 (its kind is listed in the project's `children:`)
- **WHEN** `entity.delete(type="project", id="P136")` is called without `force`
- **THEN** the call fails with code `referenced_required`, `details.referrers` listing the ADR

#### Scenario: Force delete proceeds and dangles refs

- **WHEN** `entity.delete(type="project", id="P136", force=true)` is called in the same setup
- **THEN** the project file is removed
- **AND** the ADR's `project: P136` reference becomes a pending broken_ref
