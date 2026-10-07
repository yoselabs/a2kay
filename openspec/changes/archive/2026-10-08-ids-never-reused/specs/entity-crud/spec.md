## MODIFIED Requirements

### Requirement: Create entity resolves file pattern from schema

The system SHALL, on `create(type, title, id?, parent?, fields?, body?, attach?)`, create the
entity from its type, its identity, its parent, its fields and its body, and resolve where it
is stored from the registered type's `file_pattern`, the entity's `id`, its `parent`, and a
slug the file store derives from the `title` — the caller never supplies a slug, a path or
free-form pattern arguments. `parent` SHALL take a ref or a name (mcp-surface). It SHALL write
atomically, invoke `on_create_emit` companions, resolve any pending references whose target
matches the new entity, and emit an audit log entry. When `id` is omitted and the type's
`file_pattern` carries a numeric `{id}` or `{n}` placeholder, the system SHALL **auto-mint**
the id as one more than the highest numeric id this type has ever had in the vault — the
existing ones and the highest one deleted, which a delete records in `.a2kay/retired-ids.json`
— so an id once given out is never minted again (vault-global, never per-parent), minted inside
the single-writer scope, and SHALL return it in the result's `ref`. A type with no numeric placeholder is slug-named: with no `id`, its id is minted as the
slug of the `title`; with neither an `id` nor a non-blank title, the call SHALL fail
`id_required`. An `id` already taken SHALL fail `id_exists` with `details.ref`, unless the
create is a retry of the one that took it ("A retried create returns the first entity"). A
`fields` key naming a server-owned value (`type`, `id`, `created`, `updated`, `attachments`,
`projection_status`, `projection`) SHALL fail `server_owned_key`. There is no separate
`next_id` verb.

The result SHALL be `{ref, version, changed, warnings, emitted}` where `emitted` lists the
companions created as refs. It SHALL carry no path.

The `{n}` placeholder SHALL NOT be filled with the id. It is the entity's position among the
files already in its target folder, filled as described in "A `{n}` is a position in the
parent's folder".

#### Scenario: Project create produces folder + README + timeline

- **GIVEN** `project` type is registered with `file_pattern="Projects/{id:03}-{slug}/README.md"` and `on_create_emit=["timeline"]`
- **WHEN** `create(type="project", id="137", title="Example")` is called
- **THEN** the file `Projects/137-example/README.md` exists with the given title and body
- **AND** the timeline companion exists beside it
- **AND** the result is `ref="project/137"` with the timeline companion's ref in `emitted` and no path

#### Scenario: Create with id collision fails

- **GIVEN** an entity `project/137` titled "Example" already exists
- **WHEN** `create(type="project", id="137", title="Other")` is called
- **THEN** the call fails with code `id_exists` and `details.ref == "project/137"`
- **AND** no file is written

#### Scenario: Create without an id auto-mints and returns it

- **GIVEN** the highest existing `project` numeric id in the vault is 141
- **WHEN** `create(type="project", title="New Thing")` is called with no `id`
- **THEN** the result's `ref` is `project/142`

#### Scenario: Slug-only type is not auto-minted

- **GIVEN** `note` type with `file_pattern="Notes/{slug}.md"` (no numeric placeholder)
- **WHEN** `create(type="note", title="Idea")` is called
- **THEN** the note is created at `Notes/idea.md` and the result's `ref` is `note/idea`

#### Scenario: A slug-named create with only a title mints its id from the title

- **GIVEN** `note` type with `file_pattern="Notes/{slug}.md"`
- **WHEN** `create(type="note", title="Robin Vale Intro")` is called with no `id`
- **THEN** the note is created with id `robin-vale-intro` and the result's `ref` is `note/robin-vale-intro`

#### Scenario: A slug-named create with nothing to name it by is refused

- **GIVEN** `note` type with `file_pattern="Notes/{slug}.md"`
- **WHEN** `create(type="note", title=" ", fields={"status": "draft"})` is called with no `id`
- **THEN** the call fails with code `id_required` and no file is written

#### Scenario: Create takes no storage arguments

- **WHEN** the `create` tool's input schema is inspected
- **THEN** it has no `slug`, `args`, `frontmatter`, `path` or `file_path` property

#### Scenario: A deleted id is not minted again

- **GIVEN** captures `1` and `2`, and capture `2` is deleted
- **WHEN** a capture is created with no `id`, before or after a restart
- **THEN** its ref is `capture/3`
