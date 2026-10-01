## MODIFIED Requirements

### Requirement: Create entity resolves file pattern from schema

The system SHALL, on `entity.create(type, id?, slug?, frontmatter, body?)`, create the entity from its type, its identity, its parent, its fields and its body, resolve the storage location via the registered type's `file_pattern`, write the file atomically (tempfile + rename), invoke `on_create_emit` companions, resolve any pending references whose target id matches the new entity, and emit an audit log entry. When `id` is omitted and the type's `file_pattern` carries a numeric `{id}` or `{n}` placeholder, the system SHALL **auto-mint** the id as `max(existing numeric id for this type across the whole vault) + 1` (vault-global, never per-parent), minted inside the single-writer guard so no reservation is required, and SHALL return the minted id in the create result. There is no separate `next_id` verb.

A type whose `file_pattern` has no `{id}` or `{n}` placeholder is slug-named: its id is its name. For such a type, the verb's `slug` SHALL be taken as the id when no `id` is given, and when neither is given the id SHALL be minted as the slug of the entity's `title`. A create that supplies none of `id`, `slug` or `title` for a slug-named type SHALL fail with reason `id_required`.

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

### Requirement: Committed writes stamp created and updated

The system SHALL stamp an entity's lifecycle timestamps `created` and `updated`. They are part of the entity's meta, never its fields, and SHALL be set only by the entity store — never required of, and never taken from, an ordinary field write. Timestamps use the ISO-8601 UTC form produced by the shared `now_iso()` helper.

On create the store MUST set `updated` to the current time and set `created` to a seeded creation time when the caller supplies one (migration provenance, supplied on the wire as a `created` frontmatter key) or the current time otherwise. On a write that changes the entity the store MUST set `updated` to the current time and MUST NOT modify `created`. A write that changes nothing MUST NOT move `updated`.

When the entity's file is changed outside a2kay (an editor, a `git pull`) and the change is observed by the vault watcher, the store MUST set `updated` to the time of the observed change, and MUST set `created` to that time when the file carries none. This stamp SHALL itself be a write that refreshes the derived indexes, so the watcher's observation of the stamp finds no further change and does not stamp again.

#### Scenario: Create stamps both timestamps

- **WHEN** `entity.create(type="note", slug="a", frontmatter={"title": "A"})` is called
- **THEN** the created entity's meta carries a `created` and an `updated` timestamp
- **AND** the written file carries both, as ISO-8601 UTC strings

#### Scenario: Create respects an incoming created (migration provenance)

- **WHEN** `entity.create(type="company", id="085", frontmatter={"title": "Fabrikam", "created": "2026-04-23T00:00:00Z"})` is called
- **THEN** the entity's `created` is `2026-04-23T00:00:00Z`
- **AND** `updated` is the current time, not the incoming value
- **AND** `created` is not among the entity's fields

#### Scenario: Update bumps updated but preserves created

- **GIVEN** an entity created earlier with `created = 2026-04-23T00:00:00Z`
- **WHEN** `entity.update` changes its body
- **THEN** `created` is still `2026-04-23T00:00:00Z`
- **AND** `updated` is refreshed to the current time

#### Scenario: A no-op skip does not bump updated

- **GIVEN** the migration writer skips an entity whose `source_hash` is unchanged (no `entity.update` is called)
- **THEN** the entity's `updated` timestamp is unchanged

#### Scenario: A hand edit moves updated

- **GIVEN** a running server and an entity whose `updated` is `2026-09-01T00:00:00Z`
- **WHEN** its file's body is edited in an editor and the watcher observes the change
- **THEN** the entity's `updated` is the time of the observed change
- **AND** `created` is unchanged

#### Scenario: The stamp does not re-trigger itself

- **GIVEN** the watcher has just stamped `updated` on a hand-edited entity
- **WHEN** the watcher observes the stamp's own write
- **THEN** it finds no divergence, stamps nothing, and publishes no further change event

### Requirement: One module owns every path the vault has

Resolving an entity's location, reading it, writing it, moving it, removing it, and
storing its attachments SHALL be the responsibility of a single entity store. No verb,
router, or wire model SHALL construct, join, or pattern-match a filesystem path for an
entity.

An entity SHALL be addressed above the store by `(type, id)` alone, and a parent by its
address. A store operation SHALL take no path, file name, slug or pattern placeholder, and
SHALL return entities, not paths. The identity a caller passes SHALL be canonicalized
once, on the way in, so a padded numeric id and its bare form name the same entity
everywhere.

While the wire still reports a location, the store SHALL answer "where is this entity"
through one transitional operation that returns a vault-relative location for an
address; nothing but the wire mapping and operator tooling SHALL call it.

The store SHALL be an interface with at least two adapters: one over the vault's
filesystem, and one holding entities in memory. The in-memory adapter SHALL hold entities
as fields, body and meta, never as parsed documents. A test SHALL be able to exercise the
entity verbs end to end against the in-memory adapter with no vault on disk.

#### Scenario: A verb writes without naming a location

- **GIVEN** a registered type whose `file_pattern` places entities in a folder
- **WHEN** `entity.create` is called for it
- **THEN** the verb passes the type, the identity, the parent's address and the content, and receives the created entity back
- **AND** the location the wire reports is obtained from the store's transitional locate operation

#### Scenario: A padded id and its bare form are one entity

- **GIVEN** an entity whose folder is `085` and whose frontmatter declares `id: 85`
- **WHEN** it is addressed as `085` and again as `85`
- **THEN** both resolve to the same entity, with the same uri

#### Scenario: The verbs run against no filesystem

- **GIVEN** the entity verbs wired to the in-memory adapter
- **WHEN** an entity is created, read back, updated, moved and deleted
- **THEN** every verb answers as it does against a vault, and no file is written

### Requirement: A write names the keys it changes

A caller SHALL change an entity by naming the fields to set, the fields to remove, and
optionally a new body. A caller SHALL NOT assemble a complete field mapping in order to
change one field.

The store SHALL merge field by field. The file storage SHALL apply the change to the file
it reads (read, patch, write), so author comments, key order and keys the entity model
does not carry survive in the parts of the file the write did not name.

#### Scenario: Setting one key preserves a comment on another

- **GIVEN** an entity whose file carries a `status` key with a `# set by hand` comment above it
- **WHEN** a write sets only `title`
- **THEN** the stored file still carries the comment, and `status` is unchanged

#### Scenario: Removing a key leaves the rest intact

- **GIVEN** an entity with fields `title`, `status` and `owner`
- **WHEN** a write unsets `owner`
- **THEN** `owner` is gone and `title` and `status` are unchanged

#### Scenario: An unreadable timestamp survives a write

- **GIVEN** an entity file whose `created` is `sometime in spring`, which is no timestamp
- **WHEN** a write sets `status`
- **THEN** the entity's meta reports no `created`, and the file still carries `created: sometime in spring`

### Requirement: A `{n}` is a position in the parent's folder

When a type's `file_pattern` has a `{n}` placeholder, the file storage SHALL fill it with
one more than the highest `{n}` among the files in the target folder that match the same
pattern, and with `1` when there are none. Numbers SHALL NOT be reused after a delete. A
caller SHALL NOT supply `n`: a position is rendering, and no store operation takes a
pattern placeholder. The entity's id SHALL be minted independently, vault-wide.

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

#### Scenario: A position placeholder in args is refused

- **WHEN** `entity.create(type="decision", parent="85", frontmatter={"title": "X"}, args={"n": 7})` is called
- **THEN** the call fails with reason `args_unexpected_keys` and no file is written

## ADDED Requirements

### Requirement: An entity is its type, id, parent, fields, body and meta

The entity every layer above the file storage holds SHALL consist of: its `type`; its
`id`; its `parent`, the address of the entity it is placed under or none; its `fields`,
the author's data including `title`; its `body`; and its `meta`, a typed record of what
the system knows about it — `uri`, `version`, `created`, `updated`, `attachments` and,
for a projecting entity, `projection`. It SHALL NOT carry a file path, a file name, a
slug or a frontmatter mapping.

`parent` SHALL be derived by the store from where the entity is placed, and SHALL agree
with the containment the graph index reports for the same entity.

Reading SHALL stay total: a field value is never validated or coerced on read, and a
meta value the store cannot read (a `created` that is not a timestamp) is reported as
absent rather than failing the read.

#### Scenario: A read entity carries fields and meta, not a document

- **GIVEN** project `85` titled `Acme` with one attachment `brief.pdf`
- **WHEN** the store reads it
- **THEN** its fields contain `title: Acme`, its meta lists `brief.pdf` under attachments and carries `created`, `updated`, `version` and `kay://entity/project/85`
- **AND** it carries no path and no frontmatter mapping

#### Scenario: A decision knows its parent

- **GIVEN** a decision placed under project `85`
- **WHEN** it is read
- **THEN** its parent is `kay://entity/project/85`, the same parent the graph index records for it

#### Scenario: A top-level entity has no parent

- **WHEN** project `85` is read
- **THEN** its parent is absent

### Requirement: Server-owned values are not fields

`type`, `id`, `parent`, `created`, `updated`, `attachments`, `projection_status` and
`projection` SHALL be owned by the system. The store SHALL NOT expose them among an entity's fields,
and SHALL refuse a write that names any of them as a field to set or unset, with reason
`server_owned_key`.

While the wire carries a frontmatter mapping, the entity verbs SHALL map it: on create a
`created` key seeds the creation time; `projection_status` and `projection` keys become a
projection-state write; `type`, `id` and `updated` keys are dropped, since the verb's own
arguments and the store's stamp already decide them; on update a `created` key is
dropped, since an update never changes `created`; an `attachments` key is refused with
reason `server_owned_key`, since attachments are written by attaching. A `parent` key is
the verb's `parent` argument on create, and is refused on update with reason
`server_owned_key`, since an entity changes parent by `entity.move`.

A `parent:` key already in a file is a copy of what the placement says. The store SHALL
NOT read it as the entity's parent or expose it as a field, and SHALL remove it from the
file on the entity's next write.

#### Scenario: A stale `parent:` key leaves the file on the next write

- **GIVEN** a decision file under project `85` whose frontmatter still says `parent: project/85`
- **WHEN** its `status` is updated
- **THEN** the file no longer has a `parent:` key, and the entity's parent is still `kay://entity/project/85`

#### Scenario: A read never lists a server-owned value as a field

- **GIVEN** an entity file whose frontmatter has `type`, `created`, `updated`, `attachments` and `title`
- **WHEN** the store reads it
- **THEN** its fields contain `title` and none of the others

#### Scenario: A store write naming a server-owned key is refused

- **WHEN** a store write sets the field `updated`
- **THEN** it fails with reason `server_owned_key` and nothing is written

#### Scenario: Attachments cannot be written as frontmatter

- **WHEN** `entity.update(type="project", id="85", frontmatter={"attachments": []})` is called
- **THEN** the call fails with reason `server_owned_key` and the entity's attachments are unchanged

### Requirement: A file name renders from the entity

How an entity is named on disk SHALL be decided by the file storage from the entity
alone. For a type whose `file_pattern` has an `{id}` or `{n}` slot, `{slug}` SHALL be the
slug of the entity's `title` at create, or its id when it has no title. For a slug-named
type, `{slug}` SHALL be the id. A later change of `title` SHALL NOT rename the file; a
move keeps the name it had.

#### Scenario: A numbered project is named after its title

- **GIVEN** `project` with `file_pattern="Projects/{id:03}-{slug}/README.md"`
- **WHEN** project `90` is created with title `Fabrikam Rollout`
- **THEN** its file is `Projects/090-fabrikam-rollout/README.md`

#### Scenario: Retitling does not rename

- **GIVEN** project `90` at `Projects/090-fabrikam-rollout/README.md`
- **WHEN** its title is updated to `Contoso Rollout`
- **THEN** the file stays at `Projects/090-fabrikam-rollout/README.md` and its title field is `Contoso Rollout`
