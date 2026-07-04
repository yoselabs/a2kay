## MODIFIED Requirements

### Requirement: Create entity resolves file pattern from schema

The system SHALL, on `entity.create(kind, id?, slug?, frontmatter, body?)`, resolve the storage path via the registered kind's `file_pattern`, write the file atomically (tempfile + rename), invoke `on_create_emit` companions, resolve any pending references whose target id matches the new entity, and emit an audit log entry. When `id` is omitted and the kind's `file_pattern` carries a numeric `{id}` or `{n}` placeholder, the system SHALL **auto-mint** the id as `max(existing numeric id for this kind across the whole vault) + 1` (vault-global, never per-parent), formatted to the placeholder width, minted inside the single-writer guard so no reservation is required, and SHALL return the minted id in the create result. A slug-only kind (no numeric placeholder) still requires a `slug` (or derives it) and is not auto-minted. There is no separate `next_id` verb.

#### Scenario: Project create produces folder + README + timeline

- **GIVEN** `project` kind is registered with `file_pattern="Projects/{id}-{slug}/README.md"` and `on_create_emit=["timeline"]`
- **WHEN** `entity.create(kind="project", id="137", slug="example", frontmatter={"title": "Example"})` is called
- **THEN** the file `Projects/137-example/README.md` exists with the given frontmatter and the project template body
- **AND** the file `Projects/137-example/timeline.md` exists with the timeline template
- **AND** the audit log records two create entries

#### Scenario: Create with id collision fails

- **GIVEN** an entity `(kind="project", id="137")` already exists
- **WHEN** `entity.create(kind="project", id="137", slug="other")` is called
- **THEN** the call fails with reason `id_exists`
- **AND** no file is written

#### Scenario: Create without an id auto-mints and returns it

- **GIVEN** the highest existing `project` numeric id in the vault is 141
- **WHEN** `entity.create(kind="project", slug="new-thing", frontmatter={"title": "New"})` is called with no `id`
- **THEN** the entity is created with id `142`
- **AND** the create result reports the minted id `142`

#### Scenario: Slug-only kind is not auto-minted

- **GIVEN** `note` kind with `file_pattern="Notes/{slug}.md"` (no numeric placeholder)
- **WHEN** `entity.create(kind="note", slug="idea", frontmatter={"title": "Idea"})` is called
- **THEN** the note is created at `Notes/idea.md` using the given slug, with no minted numeric id
