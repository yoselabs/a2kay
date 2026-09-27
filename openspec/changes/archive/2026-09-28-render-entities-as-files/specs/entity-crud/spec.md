## MODIFIED Requirements

### Requirement: Create entity resolves file pattern from schema

The system SHALL, on `entity.create(type, id?, slug?, frontmatter, body?)`, resolve the storage path via the registered type's `file_pattern`, write the file atomically (tempfile + rename), invoke `on_create_emit` companions, resolve any pending references whose target id matches the new entity, and emit an audit log entry. When `id` is omitted and the type's `file_pattern` carries a numeric `{id}` or `{n}` placeholder, the system SHALL **auto-mint** the id as `max(existing numeric id for this type across the whole vault) + 1` (vault-global, never per-parent), minted inside the single-writer guard so no reservation is required, and SHALL return the minted id in the create result. A slug-only type (no numeric placeholder) still requires a `slug` (or derives it) and is not auto-minted. There is no separate `next_id` verb.

The `{n}` placeholder SHALL NOT be filled with the id. It is the entity's position among the files already in its target folder, filled as described in "A `{n}` is a position in the parent's folder".

#### Scenario: Project create produces folder + README + timeline

- **GIVEN** `project` type is registered with `file_pattern="Projects/{id:03}-{slug}/README.md"` and `on_create_emit=["timeline"]`
- **WHEN** `entity.create(type="project", id="137", slug="example", frontmatter={"title": "Example"})` is called
- **THEN** the file `Projects/137-example/README.md` exists with the given frontmatter and the project template body
- **AND** the file `Projects/137-example/timeline.md` exists with the timeline template
- **AND** the audit log records two create entries

#### Scenario: Create with id collision fails

- **GIVEN** an entity `(type="project", id="137")` already exists
- **WHEN** `entity.create(type="project", id="137", slug="other")` is called
- **THEN** the call fails with reason `id_exists`
- **AND** no file is written

#### Scenario: Create without an id auto-mints and returns it

- **GIVEN** the highest existing `project` numeric id in the vault is 141
- **WHEN** `entity.create(type="project", slug="new-thing", frontmatter={"title": "New"})` is called with no `id`
- **THEN** the entity is created with id `142`
- **AND** the create result reports the minted id `142`

#### Scenario: Slug-only type is not auto-minted

- **GIVEN** `note` type with `file_pattern="Notes/{slug}.md"` (no numeric placeholder)
- **WHEN** `entity.create(type="note", slug="idea", frontmatter={"title": "Idea"})` is called
- **THEN** the note is created at `Notes/idea.md` using the given slug, with no minted numeric id

## ADDED Requirements

### Requirement: An entity's id is written once

When a type's `file_pattern` has an `{id}` slot, the written file SHALL carry the id only in
its path: create SHALL NOT write an `id` frontmatter key, and SHALL drop one supplied by a
template. When the pattern has no `{id}` slot, the id SHALL be written in frontmatter, which
is then the only place it exists.

Reading SHALL accept both: a file that still carries `id:` in frontmatter is identified by
its path first, as before.

#### Scenario: A numbered folder holds the id

- **GIVEN** `project` with `file_pattern="Projects/{id:03}-{slug}/README.md"` and a template containing `id: "{{ id }}"`
- **WHEN** project `85` is created with slug `acme`
- **THEN** the file is `Projects/085-acme/README.md` and its frontmatter has no `id` key

#### Scenario: A slug-named entity keeps its id in frontmatter

- **GIVEN** `note` with `file_pattern="Notes/{slug}.md"`
- **WHEN** a note is created and later its slug is renamed
- **THEN** its frontmatter `id` is written on create and its identity survives the rename

### Requirement: A `{n}` is a position in the parent's folder

When a type's `file_pattern` has a `{n}` placeholder and the caller supplies none, the
system SHALL fill it with one more than the highest `{n}` among the files in the target
folder that match the same pattern, and with `1` when there are none. Numbers SHALL NOT be
reused after a delete. A caller MAY supply `n` explicitly. The entity's id SHALL be minted
independently, vault-wide.

A move SHALL give the entity the next `{n}` in its destination folder. Its id SHALL NOT
change, so links to it keep resolving.

#### Scenario: Numbering restarts in each project

- **GIVEN** project `85` with decisions `0001-a.md` and `0002-b.md`, and project `90` with none
- **WHEN** a decision is created under each
- **THEN** the one under `85` is `0003-…md` and the one under `90` is `0001-…md`, and their ids differ

#### Scenario: A gap is not refilled

- **GIVEN** decisions `0001-a.md` and `0003-c.md` in one folder
- **WHEN** a decision is created there
- **THEN** it is `0004-…md`

#### Scenario: A move renumbers in the destination

- **GIVEN** decision `0002-x.md` under project `85`, and project `90` holding `0001-y.md`
- **WHEN** the decision is moved to project `90`
- **THEN** it becomes `0002-x.md` under `90`, with the same id and uri
