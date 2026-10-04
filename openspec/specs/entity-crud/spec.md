# entity-crud Specification

## Purpose
The core write path over the vault: create, read, update, delete, move, and list, with the file pattern resolved from the type's schema rather than chosen by the caller. Reads return frontmatter, body, and resolved relations; updates preserve fields nobody touched; deletes refuse when a required relation still points in; moves re-resolve the file pattern atomically. Every committed write stamps timestamps, self-declares its type in frontmatter, and publishes a `ChangeEvent`, which is what makes the rest of the system reactive.

## Requirements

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

### Requirement: Move re-resolves file pattern atomically

The system SHALL, on `entity.move(type, id, new_parent?, version?, force?)`, re-resolve the file_pattern for the entity's **new location** and atomically rename the file (or folder, for folder-rooted entities), emitting one audit entry. Cross-device renames fall back to copy-and-delete with an explicit audit marker. When `version` is supplied it is enforced per the optimistic-concurrency capability against the moved entity before the rename. `move` is **id-preserving**: it relocates an entity but does not change its `id`. It has no `new_id` parameter, and because links are id-anchored ([[id-links]]) and the id does not change, `move` rewrites **no** referrers — the previous referrer-frontmatter rewrite is removed. Re-identifying an entity (changing its id) is not a `move`; it is a separate future operation.

#### Scenario: Relocate under a new parent preserves id and links

- **GIVEN** an entity whose file_pattern is parent-rooted and 3 nodes link to it via `[[type/id]]`
- **WHEN** `entity.move(type=…, id=…, new_parent=…)` is called
- **THEN** the entity's file moves under the new parent's path
- **AND** its `id` is unchanged and all 3 inbound links still resolve (no referrer rewrites)
- **AND** the audit log records one move entry

#### Scenario: Move does not accept an id change

- **WHEN** a caller attempts to change an entity's id via `move`
- **THEN** there is no `new_id` parameter to do so (the entity's id is immutable under move)

### Requirement: List paginated via Page

The system SHALL, on `entity.list(type, filter?, limit?, cursor?)`, return a `Page[Entity]` with `items` (up to `limit`), `next_cursor` (or null), and `total_count` when cheap to compute.

#### Scenario: List with cursor pagination

- **GIVEN** 50 projects exist
- **WHEN** `entity.list(type="project", limit=20)` is called
- **THEN** the response has 20 items and a non-null `next_cursor`

### Requirement: Committed entity writes publish a ChangeEvent

A committed entity write SHALL publish exactly one `ChangeEvent` to the in-process
change bus, **after** the write is durable (file written, graph re-indexed, search
updated) and **only** on success. A write that is rejected (validation failure,
precondition/version mismatch, or any raised error) SHALL publish nothing. A write that
changes nothing SHALL publish nothing either — an event states that an entity changed,
and an identical rewrite is not a change. The event SHALL carry the entity `type`, `id`,
resolved `uri`, the mutation `op` (`created` for create, `updated` for update, `deleted`
for delete, `moved` for move — with the pre-move `old_uri`), the `instance`, and a
timestamp. The write verbs' return contracts gain a flag stating whether the write
changed anything; they are otherwise unchanged.

#### Scenario: a successful create publishes a created event

- **WHEN** `create` writes a new entity through the validated path
- **THEN** a `ChangeEvent` with `op = "created"` and the new entity's `type`/`id`/`uri` is published after the write commits

#### Scenario: a successful delete publishes a deleted event

- **WHEN** `delete` removes an entity
- **THEN** a `ChangeEvent` with `op = "deleted"` and that entity's `uri` is published

#### Scenario: a move publishes a moved event with the old uri

- **WHEN** `move` relocates an entity
- **THEN** a `ChangeEvent` with `op = "moved"` carries both the current `uri` and the pre-move `old_uri`

#### Scenario: a rejected write publishes nothing

- **WHEN** a write is refused by validation or by a stale `if_version` precondition
- **THEN** no `ChangeEvent` is published

#### Scenario: an unchanged write publishes nothing

- **WHEN** an update writes content identical to what is stored
- **THEN** no `ChangeEvent` is published, and the result reports that nothing changed

#### Scenario: no subscriber is a no-op

- **WHEN** a write commits and no subscriber is attached to the bus (e.g. a one-shot CLI verb)
- **THEN** publishing the event does nothing and the write returns normally

### Requirement: Entities self-declare their type in frontmatter

To make the vault readable by external OKF tooling, `create` SHALL write the entity's classifier into its frontmatter as `type: <type>`. `move`, which re-resolves the file pattern and may change the type, SHALL rewrite `type:` to the new path-inferred type. `update` preserves it untouched. Path-inference remains the **authority** — read and index continue to derive an entity's type from its `file_pattern`; the stored `type:` is a declared, OKF-readable mirror, never the source of truth.

#### Scenario: Create persists the declared type

- **WHEN** `entity.create(type="project", slug="example", frontmatter={"title": "Example"})` is called
- **THEN** the created entity's frontmatter contains `type: project`

#### Scenario: Move rewrites the declared type

- **GIVEN** an entity whose path-inferred type changes as a result of a move
- **WHEN** `entity.move(...)` re-resolves it to a new path with a different type
- **THEN** the moved entity's frontmatter `type:` is rewritten to the new path-inferred type

#### Scenario: Path inference stays authoritative

- **GIVEN** an entity read or indexed from the vault
- **WHEN** its type is determined
- **THEN** the type comes from the `file_pattern` match, not from the stored `type:` frontmatter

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

### Requirement: An unchanged write changes nothing and says so

A write whose merged content equals the entity's current content SHALL write no file,
refresh no derived index, and publish no change event. Every write result SHALL carry a
flag stating whether anything changed.

This exists because an agent re-sending content it already sent is ordinary, and today
it is indistinguishable from a real edit: it rewrites the file, re-indexes it, publishes
a `ChangeEvent`, and can re-fire a job trigger on its own unchanged output.

#### Scenario: Re-sending identical content is a no-op

- **GIVEN** an entity that was just written
- **WHEN** the identical frontmatter and body are written again
- **THEN** the result reports that nothing changed, the file's modification time is untouched, and no change event is published

#### Scenario: A real edit reports a change

- **GIVEN** the same entity
- **WHEN** one frontmatter value is written with a different value
- **THEN** the result reports that something changed, and a change event is published

### Requirement: `body` is a reserved frontmatter field name

An entity type SHALL NOT declare a frontmatter field named `body`. The body is the
entity's one unstructured-content field and is already a declared slot with its own
policy; a frontmatter field of the same name would give one entity two bodies.

#### Scenario: A type declaring a body field is refused

- **GIVEN** an ontology type definition declaring a field named `body`
- **WHEN** it is validated
- **THEN** it is refused, naming the reserved field

### Requirement: Metadata reads never open a document

A read whose every answer is already held by a derived index SHALL be served from that
index, and SHALL NOT open an entity's file. The module that serves such reads SHALL hold
no vault root, so that reading a file from it is not possible rather than merely
discouraged.

Listing a type's entities SHALL be such a read: its uri, type, id, title and path are all
index columns.

#### Scenario: Listing a type reads no file

- **GIVEN** a vault with entities of a registered type
- **WHEN** `entity.list` is called for it
- **THEN** the page is served from the index and no entity file is opened

#### Scenario: An unregistered type is still an error

- **GIVEN** a type name that is not registered
- **WHEN** `entity.list` is called for it
- **THEN** it is refused as an unknown type, rather than answered with an empty page

### Requirement: The listing verb and the graph query agree

`entity.list` and `graph.query` SHALL return the same rows for the same type, including
the same id for every entity. Where an entity's frontmatter id and its path-derived id
disagree, both verbs SHALL report the path-derived one, per ADR 0032.

#### Scenario: Both verbs report the same rows

- **GIVEN** several entities of one type
- **WHEN** both verbs are asked for that type
- **THEN** they return the same set of uri/type/id/title/path rows

#### Scenario: A padded folder reports the folder's id

- **GIVEN** an entity in a folder named `085` whose frontmatter declares `id: 85`
- **WHEN** either verb lists that type
- **THEN** both report the canonical id `85`, derived from the path

### Requirement: Listing pages in path order and its cursor resumes

`entity.list` SHALL order by vault-relative path and SHALL key its cursor on that path,
so a cursor issued before the listing moved onto the index still resumes in the right
place. Pagination SHALL be keyset, never offset.

#### Scenario: A cursor resumes without repeating or dropping

- **GIVEN** more entities of a type than one page holds
- **WHEN** the first page's cursor is used to fetch the next
- **THEN** the second page shares no entity with the first, and the two together are in path order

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

### Requirement: Admin writes to entities are entity writes

An admin verb that changes an entity file (`profile_set`, `resync_link_names`) SHALL write
through the entity store — the single-writer scope, validation and reindex — and SHALL
publish a change event for each entity it changed. It SHALL NOT write entity files
directly. Markdown that is no entity SHALL be left untouched by `resync_link_names` and
counted as `skipped_non_entity`.

#### Scenario: Setting the profile fires its triggers

- **GIVEN** a trusted job triggered on `profile.updated`
- **WHEN** `admin.profile_set` changes the kernel
- **THEN** a `profile.updated` change event is published and the graph reflects the new kernel

### Requirement: Update merges inline items by their key

When `update` receives a list for a field of type `list[<inline kind>]`, the system SHALL merge it
into the stored list item by item, matching on the item's `id`, else its key field (a statement's
`content`). A matched item SHALL have the sent fields replaced and its other fields kept; an
unmatched item SHALL be appended; stored items not sent SHALL be unchanged; an item sent with
`"$delete": true` SHALL be removed, and one that matches nothing is ignored. `$delete` SHALL never
be stored. A caller that means to replace the whole list unsets the field and sets it in one write.

#### Scenario: One statement changes, its siblings stay

- **GIVEN** a company with three statements
- **WHEN** `update` sends `statements: [{content: "Robin works at Acme", rejected_evidence: ["[[source/12]]"]}]`
- **THEN** that statement gains `rejected_evidence`
- **AND** the other two statements are unchanged

#### Scenario: An item is removed by key

- **WHEN** `update` sends `statements: [{content: "Robin works at Acme", "$delete": true}]`
- **THEN** that statement is gone and the others remain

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
dropped, since an update never changes `created`; an `attachments` key equal to the
entity's stored attachments is dropped, since a read-edit-send-back carries it unchanged,
and any other `attachments` value is refused with reason `server_owned_key`, since
attachments are written by attaching. A `parent` key is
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

- **GIVEN** project `85` has one attachment, `deck.pdf`
- **WHEN** `entity.update(type="project", id="85", frontmatter={"attachments": []})` is called
- **THEN** the call fails with reason `server_owned_key` and the entity's attachments are unchanged

#### Scenario: Unchanged attachments sent back are ignored

- **GIVEN** project `85` has one attachment and an agent read it
- **WHEN** the agent sends the read's whole `frontmatter` back with only `status` changed
- **THEN** the update succeeds, `status` changes, and the attachments are unchanged

#### Scenario: Sending back exactly what was read changes nothing

- **GIVEN** an agent read project `85`, attachments included
- **WHEN** it sends the read's `frontmatter` back unchanged
- **THEN** the result says `changed: false` and no change event is published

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

### Requirement: A link field is written as type/id or a name

Create and update SHALL accept a link field value — top level or inside an inline item — as a
`type/id` string, a name, a `[[…]]` string, or the `{ref, title}` mapping a read returns. A value
read and sent back unchanged SHALL write the same link. Resolution, refusal and storage follow
id-links ("A link field value resolves when it is written").

#### Scenario: A read value round-trips

- **GIVEN** a person whose read returns `employer: [{"ref": "company/85", "title": "Acme"}]`
- **WHEN** the person is updated with that same `employer` value
- **THEN** the write reports `changed: false`

#### Scenario: A legacy wikilink input is still accepted

- **GIVEN** company `Acme` with id 85
- **WHEN** a person is created with `employer: ["[[Acme]]"]`
- **THEN** the link is bound to `company/85` and stored `[[company/85|Acme]]`

### Requirement: A link field reads as ref and title

Read SHALL return each link field value as `{ref, title}`. `ref` SHALL be the target's `type/id`
as the graph currently binds it, or null while the link waits. `title` SHALL be the target's
current title when bound, else the text as written. A list field SHALL read as a list of these;
inline items' link fields SHALL read the same way. The stored display text SHALL NOT be returned
as the title of a bound link.

#### Scenario: A bound link reads with the target's current title

- **GIVEN** a person whose file holds `employer: ["[[company/85|Acme]]"]` and company 85 now titled `Acme Holdings`
- **WHEN** the person is read
- **THEN** `employer` is `[{"ref": "company/85", "title": "Acme Holdings"}]`

#### Scenario: A waiting link reads with a null ref

- **GIVEN** a person whose file holds `employer: ["[[Fabrikam]]"]` and nothing answers to `Fabrikam`
- **WHEN** the person is read
- **THEN** `employer` is `[{"ref": null, "title": "Fabrikam"}]`

#### Scenario: A link to a deleted entity reads as waiting

- **GIVEN** a person whose file holds `employer: ["[[company/85|Acme]]"]`
- **WHEN** company 85 is deleted and the person is read
- **THEN** `employer` is `[{"ref": null, "title": "Acme"}]`

#### Scenario: An inline item's link reads the same way

- **GIVEN** a person statement with `evidence: ["[[source/7|Acme contract]]"]`
- **WHEN** the person is read
- **THEN** the statement's `evidence` is `[{"ref": "source/7", "title": "Acme contract"}]`

### Requirement: A write reports unresolved body mentions

Body mentions SHALL keep `[[…]]` as their syntax and SHALL be stored as written. The result of a
create or update SHALL list, as `unresolved_mentions`, each body mention of the written entity
(outside code spans) that binds to no entity or to several, with the text as written and, when
several match, the candidates as `{ref, title}`. An unresolved mention SHALL NOT refuse the write.

#### Scenario: A mention of nothing is reported, not refused

- **GIVEN** nothing answers to `Fabrikam`
- **WHEN** a note is created with body `Met [[Fabrikam]] today`
- **THEN** the create succeeds and `unresolved_mentions` is `[{"text": "Fabrikam", "candidates": []}]`

#### Scenario: An ambiguous mention lists its candidates

- **GIVEN** companies `Acme` (id 85) and `Acme` (id 91)
- **WHEN** a note is updated with body `Call with [[Acme]]`
- **THEN** `unresolved_mentions` names `Acme` with candidates `company/85` and `company/91`

#### Scenario: A resolved mention is not reported

- **GIVEN** one person titled `Robin Vale`
- **WHEN** a note is created with body `Lunch with [[Robin Vale]]`
- **THEN** `unresolved_mentions` is empty
