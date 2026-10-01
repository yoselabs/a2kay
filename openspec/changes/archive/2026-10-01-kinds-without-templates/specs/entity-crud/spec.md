## MODIFIED Requirements

### Requirement: Create entity resolves file pattern from schema

The system SHALL, on `entity.create(type, id?, slug?, frontmatter, body?)`, create the entity from its type, its identity, its parent, its fields and its body, resolve the storage location via the registered type's `file_pattern`, write the file atomically (tempfile + rename), invoke `on_create_emit` companions, resolve any pending references whose target id matches the new entity, and emit an audit log entry. When `id` is omitted and the type's `file_pattern` carries a numeric `{id}` or `{n}` placeholder, the system SHALL **auto-mint** the id as `max(existing numeric id for this type across the whole vault) + 1` (vault-global, never per-parent), minted inside the single-writer guard so no reservation is required, and SHALL return the minted id in the create result. There is no separate `next_id` verb.

A type whose `file_pattern` has no `{id}` or `{n}` placeholder is slug-named: its id is its name. For such a type, the verb's `slug` SHALL be taken as the id when no `id` is given, and when neither is given the id SHALL be minted as the slug of the entity's `title`. A create that supplies none of `id`, `slug` or `title` for a slug-named type SHALL fail with reason `id_required`.

The `{n}` placeholder SHALL NOT be filled with the id. It is the entity's position among the files already in its target folder, filled as described in "A `{n}` is a position in the parent's folder".

#### Scenario: Project create produces folder + README + timeline

- **GIVEN** `project` type is registered with `file_pattern="Projects/{id:03}-{slug}/README.md"` and `on_create_emit=["timeline"]`
- **WHEN** `entity.create(type="project", id="137", frontmatter={"title": "Example"})` is called
- **THEN** the file `Projects/137-example/README.md` exists with the given fields and body
- **AND** the file `Projects/137-example/timeline.md` exists
- **AND** the audit log records two create entries

#### Scenario: Create with id collision fails

- **GIVEN** an entity `(type="project", id="137")` already exists
- **WHEN** `entity.create(type="project", id="137", frontmatter={"title": "Other"})` is called
- **THEN** the call fails with reason `id_exists`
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
- **THEN** the call fails with reason `id_required` and no file is written

### Requirement: An entity's id is written once

When a type's `file_pattern` has an `{id}` slot, the written file SHALL carry the id only in
its path: create SHALL NOT write an `id` frontmatter key. When the pattern has no `{id}` slot, the id SHALL be written in frontmatter, which
is then the only place it exists.

Reading SHALL accept both: a file that still carries `id:` in frontmatter is identified by
its path first, as before.

#### Scenario: A numbered folder holds the id

- **GIVEN** `project` with `file_pattern="Projects/{id:03}-{slug}/README.md"`
- **WHEN** project `85` is created with slug `acme`
- **THEN** the file is `Projects/085-acme/README.md` and its frontmatter has no `id` key

#### Scenario: A slug-named entity keeps its id in frontmatter

- **GIVEN** `note` with `file_pattern="Notes/{slug}.md"`
- **WHEN** a note is created and later its slug is renamed
- **THEN** its frontmatter `id` is written on create and its identity survives the rename

## REMOVED Requirements

### Requirement: Companion templates render with the container's timestamps

**Reason**: There are no templates (kinds-without-templates); a companion's `created` is stamped by the store like any entity's.

**Migration**: Nothing.
