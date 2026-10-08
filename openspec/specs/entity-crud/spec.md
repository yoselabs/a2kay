# entity-crud Specification

## Purpose
The core write path over the vault: create, read, update, delete, move, and list, with the file pattern resolved from the type's schema rather than chosen by the caller. Reads return frontmatter, body, and resolved relations; updates preserve fields nobody touched; deletes refuse when a required relation still points in; moves re-resolve the file pattern atomically. Every committed write stamps timestamps, self-declares its type in frontmatter, and publishes a `ChangeEvent`, which is what makes the rest of the system reactive.

## Requirements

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

### Requirement: Update preserves untouched fields

The system SHALL, on `update(ref, version, title?, parent?, fields?, add?, remove?, body?, edits?,
force?, attach?)`, apply `fields` to the entity's existing fields (fields not named are
preserved), then `remove`, then `add`; replace the title only if `title` is supplied and the body
only if `body` or `edits` is supplied, place the entity under `parent` when it is supplied
("Reparenting is an update"), and emit an audit log entry. A server-owned key in `fields`, `add`
or `remove` SHALL fail `server_owned_key`. An entity whose stored document does not parse SHALL
fail the update with `entity_unreadable` and SHALL NOT be overwritten. Updates run through
validation and may produce warnings without blocking. `version` is required and enforced per the
optimistic-concurrency capability (a stale token fails `version_conflict` carrying the current
entity; `force` bypasses). The result SHALL be `{ref, version, changed, warnings, members?}` with
the new post-write version.

`fields` follows one rule at every depth. A value of `null` removes that key. An `object` field
(`extra` included, which a plain read leaves out) sent as a mapping SHALL be applied to the stored
mapping as a JSON merge patch (RFC 7396), in nested mappings too: a key with a value sets or
replaces that key, a key whose value is `null` is removed, and a key not sent is kept; a mapping
the merge leaves with no keys SHALL be removed. Every other value, a `list[...]` included, is
replaced whole. A non-null value for a `set[...]` field, at any depth, SHALL fail
`invalid_argument` (`details.argument == "fields"`, `details.field` naming it, as a dotted path
when nested) before any write, with a hint naming `add` and `remove`: a set is never replaced by
`fields`. `create` takes a set's members in `fields`.

#### Scenario: Partial frontmatter update preserves other keys

- **GIVEN** entity `project/136` has title "X" and fields `{status: "open", owner: "Robin Vale"}`
- **WHEN** `update(ref="project/136", version=…, fields={"status": "closed"})` is called
- **THEN** its title is still "X" and its fields become `{status: "closed", owner: "Robin Vale"}`

#### Scenario: unset removes a field

- **GIVEN** the same entity
- **WHEN** `update(ref="project/136", version=…, fields={"owner": null})` is called
- **THEN** `owner` is gone, the title and `status` are unchanged, and the result reports `changed=true`

#### Scenario: A field both set and unset is refused

- **GIVEN** a claim whose `evidence` (`set[link[signal]]`) holds `signal/1` and `signal/2`
- **WHEN** `update(ref=<the claim>, version=…, fields={"evidence": ["signal/3"]})` is called
- **THEN** it fails with `invalid_argument`, `details.field == "evidence"`, the hint names `add` and `remove`, and nothing is written

#### Scenario: Update of an unparseable entity leaves the file alone

- **GIVEN** the stored document of `project/136` holds frontmatter that is not a mapping
- **WHEN** `update(ref="project/136", version=…, fields={"status": "closed"})` is called
- **THEN** the call fails with code `entity_unreadable`
- **AND** the stored bytes are unchanged

#### Scenario: Adding a key to extra keeps the others

- **GIVEN** project `1` with `extra: {source: "Acme wiki", rows: {a: 1, b: 2}}`
- **WHEN** a plain read is taken and `update(ref="project/1", version=…, fields={"extra": {"reviewed": true, "rows": {"c": 3}}})` is called
- **THEN** `extra` is `{source: "Acme wiki", rows: {a: 1, b: 2, c: 3}, reviewed: true}`

#### Scenario: A null in extra removes that key

- **GIVEN** the same project
- **WHEN** `update(ref="project/1", version=…, fields={"extra": {"source": null, "rows": {"a": null}}})` is called
- **THEN** `extra` is `{rows: {b: 2}}`

#### Scenario: An update without extra leaves it untouched

- **GIVEN** the same project
- **WHEN** `update(ref="project/1", version=…, fields={"status": "closed"})` is called
- **THEN** `extra` is unchanged

#### Scenario: Removing the last key removes extra

- **GIVEN** project `1` with `extra: {source: "Acme wiki"}`
- **WHEN** `update(ref="project/1", version=…, fields={"extra": {"source": null}})` is called
- **THEN** the entity has no `extra` field

#### Scenario: A list inside extra is replaced, not merged

- **GIVEN** project `1` with `extra: {tags: ["a", "b"]}`
- **WHEN** `update(ref="project/1", version=…, fields={"extra": {"tags": ["c"]}})` is called
- **THEN** `extra.tags` is `["c"]`

#### Scenario: A declared object merges the same way

- **GIVEN** a person with `relationship: {status: active, trust: high}`
- **WHEN** `update(fields={"relationship": {"trust": null, "status": "paused"}})` is called
- **THEN** `relationship` is `{status: paused}`

### Requirement: Delete refuses if required-relation incoming

The system SHALL, on `delete(ref, version?, force?)`, refuse while the entity contains children
(entities whose parent it is): the call fails `referenced_required` with `details.reason`
`has_children` and `details.children` listing them as refs, **with or without `force`** — children
are moved or deleted first, never orphaned. A link to the entity, in any other entity's body (`[[…]]`)
or link field, SHALL refuse the delete the same way, `details.links` listing each as `{ref, text, via}` — `via` is `body` for a `[[link]]` in the body, `field:<name>` for a link field — and the hint saying how to remove each kind (`edits` for a body, `remove` for a set field, `fields` with `null` for another field),
since it would be a broken ref once the entity is gone. `force` proceeds over links, and in the same
delete turns each body link into its display text (`[[Alpha]]` → `Alpha`, `[[project/1|the first]]`
→ `the first`; a link in a code span is not a link and is left) and removes each field link (a list
keeps its other values; a field left empty is unset), so no broken ref is left and no name is left in
a link field to bind to a later entity of the same name. A forced delete that would leave a required
field of a referrer empty SHALL be refused `referenced_required` with `details.reason`
`required_link` and `details.emptied` listing `{ref, field}`, before anything is written. When
`version` is supplied it is enforced per the optimistic-concurrency capability before deletion. The
result SHALL be `{ref, dangling_referrers}`: every entity whose links the forced delete changed, as refs.

#### Scenario: Delete blocked by required relation

- **GIVEN** a project `136` with a decision `decision/1` under it
- **WHEN** `delete(ref="project/136")` is called without `force`
- **THEN** the call fails `referenced_required`, `details.children` listing `decision/1`

#### Scenario: Force delete proceeds and dangles refs

- **WHEN** `delete(ref="project/136", force=true)` is called in the same setup
- **THEN** the call fails the same way: `force` never orphans children
- **AND** after `decision/1` is moved elsewhere, the forced delete proceeds over any remaining links

#### Scenario: Delete blocked by a body link

- **GIVEN** `project/2`'s body holds `See [[Alpha]]` and `Alpha` is `project/1`
- **WHEN** `delete(ref="project/1")` is called without `force`
- **THEN** the call fails `referenced_required` with `details.links == [{"ref": "project/2", "text": "Alpha", "via": "body"}]`

#### Scenario: Force delete reports the entities whose links it left

- **WHEN** `delete(ref="project/1", force=true)` is called in the same setup
- **THEN** the project is removed, `project/2`'s body reads `See Alpha`, no broken ref is left, and `dangling_referrers` lists `project/2`

#### Scenario: A forced delete leaves no name to bind to a namesake

- **GIVEN** a claim whose `evidence` links a signal titled "Vendor blog post"
- **WHEN** the signal is deleted with `force`, then a new signal with the same title is created
- **THEN** the claim's `evidence` no longer holds the link, and the new signal has no backlink from the claim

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

A caller SHALL change an entity by naming the fields to set or remove (`fields`, `null` removes),
the set members to add or remove (`add`, `remove`), and optionally a new body. A caller SHALL NOT
assemble a complete field mapping, or resend a whole set, in order to change one value.

The store SHALL merge field by field. The file storage SHALL apply the change to the document it
reads (read, patch, write), so author comments, key order and keys the entity model does not
carry survive in the parts of the stored document the write did not name.

#### Scenario: Setting one key preserves a comment on another

- **GIVEN** an entity whose stored `status` key carries a `# set by hand` comment above it
- **WHEN** `update` sets only the title
- **THEN** the stored file still carries the comment, and `status` is unchanged

#### Scenario: Removing a key leaves the rest intact

- **GIVEN** an entity with fields `stage`, `status` and `owner`
- **WHEN** `update` is called with `fields={"owner": null}`
- **THEN** `owner` is gone and `stage` and `status` are unchanged

#### Scenario: An unreadable timestamp survives a write

- **GIVEN** an entity whose stored `created` is `sometime in spring`, which is no timestamp
- **WHEN** `update` sets `status`
- **THEN** the entity's `meta` reports no `created`, and the stored document still carries `created: sometime in spring`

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

`entity.list` (CLI and job spoke) and `query` (`find` on MCP) SHALL return the same entities
for the same type, including the same id for every entity. Each row SHALL carry `ref`, `type`,
`id` and `title` — no path and no URI. Where an entity's frontmatter id and its path-derived id
disagree, both verbs SHALL report the path-derived one, per ADR 0032.

#### Scenario: Both verbs report the same rows

- **GIVEN** several entities of one type
- **WHEN** both verbs are asked for that type
- **THEN** they return the same set of `ref`/`type`/`id`/`title` rows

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

`add` and `remove` SHALL change a `set[...]` field member by member, at any depth, in the same
nested shape as `fields` (`add={"relationship": {"influences": ["[[company/acme]]"]}}`). A link
member SHALL match a stored one when both name the same entity (a resolved ref, a name, or the
anchored form of either); a string member when equal; an inline item by its `id` when both have
one, else by the inline kind's key field. `add` SHALL append each member not already present and,
for an inline item that matches, replace the sent item fields and keep the rest; a member already
present is no change. `remove` SHALL drop each matching member; one that matches nothing is no
change, so a retried remove is not an error. A set left with no members SHALL be removed. `remove`
applies before `add`, so a caller replacing a set removes its members and adds the new ones in one
write. `add` or `remove` naming a field that is not a `set[...]` SHALL fail `invalid_argument`
(`details.argument` naming the parameter, `details.field` the field) before any write. `add`
members are resolved and checked like `fields` values: a link that names nothing is refused or
waits exactly as it would in `fields`. `remove` members are never resolved, so a link to an entity
that no longer exists can be removed. The result's `members` SHALL map each set the call's `add`
or `remove` named (a dotted path when nested) to its members after the write: a link as its ref
(its text while unbound), a string as itself, an inline item as its key value.

#### Scenario: One statement changes, its siblings stay

- **GIVEN** a person with three `employment` items (`set[employment]`, key `company`)
- **WHEN** `update` sends `add={"employment": [{company: "[[company/acme]]", until: "2026-09"}]}`
- **THEN** the Acme item gains `until` and keeps its `role`
- **AND** the other two items are unchanged

#### Scenario: An item is removed by key

- **WHEN** `update` sends `remove={"employment": [{company: "[[company/acme]]"}]}`
- **THEN** the Acme item is gone and the others remain

#### Scenario: Adding one link keeps the others

- **GIVEN** a claim whose `evidence` holds `signal/1` and `signal/2`
- **WHEN** `update(add={"evidence": ["signal/3"]})` is called
- **THEN** `evidence` holds `signal/1`, `signal/2` and `signal/3`, and `members` is `{"evidence": ["signal/1", "signal/2", "signal/3"]}`

#### Scenario: Adding a link already there changes nothing

- **WHEN** `update(add={"evidence": ["signal/1"]})` is called on the same claim
- **THEN** the result reports `changed=false`

#### Scenario: Removing one link keeps the others

- **WHEN** `update(remove={"evidence": ["[[signal/2]]"]})` is called
- **THEN** `evidence` holds `signal/1` only

#### Scenario: A set inside an object changes by add

- **GIVEN** a person with `relationship: {trust: high, influences: ["[[company/1]]"]}`
- **WHEN** `update(add={"relationship": {"influences": ["company/2"]}})` is called
- **THEN** `influences` holds both companies, `trust` is unchanged, and `members` has key `relationship.influences`

#### Scenario: add on a field that is not a set is refused

- **WHEN** `update(add={"status": ["open"]})` is called on a claim
- **THEN** it fails `invalid_argument` with `details.argument == "add"` and `details.field == "status"`, and nothing is written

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

`read` SHALL list the entity's authored links in one list, `links`, each row
`{ref, title, edge, dir}`: `dir` is `out` for a link the entity holds and `in` for a link another
entity holds to it; `edge` is the graph's edge type (a link field's name, or `mention` for a body
wikilink); `ref` and `title` name the entity at the other end, the title taken from the graph
index in the same query (no read per row). A link still waiting for its target SHALL be a row
with `ref` null and `title` the text as written. A `mention` row SHALL also carry `text`, the
wikilink's source as written in the body (`project/85|Acme` for `[[project/85|Acme]]`), so a
client can match each body wikilink to its row; no other row carries `text`. A row SHALL carry no
`type` (it is the ref's prefix) and no origin. Containment (`contained_in`) and owner-to-inline-item
edges SHALL NOT be rows in either direction: the parent chain is `ancestors`, the children are
`find(parent=…)`. Rows SHALL be distinct on `(ref, edge, dir)` (a waiting link on its text), and
ordered: link-field edges before `mention`; a link field's `out` before its `in`, a mention's
`in` before its `out` (an outgoing mention is in the body already); then by `edge`, then by
`ref`. At most 20 rows: past the cap, every `(edge, dir)` group SHALL keep its first two rows
and the rest SHALL fill in that order, so one large group cannot hide another. Whenever a link is left out — a child or
a row past the cap — the read SHALL carry `link_counts`: the number of distinct linked entities
per `<dir>:<type>:<edge>` over every link, children included (a waiting link counted under the
type `waiting`); `find(backlinks_of=…, edge=…)` and `find(outgoing_of=…, edge=…)` list them all.
When nothing is left out, `link_counts` SHALL be absent.

#### Scenario: Children are counted, not listed

- **GIVEN** project `1` with 25 child decisions and one project that mentions it
- **WHEN** `read(ref="project/1")` is called
- **THEN** `links` is exactly one row: the mentioning project, `edge` `mention`, `dir` `in`
- **AND** `link_counts["in:decision:contained_in"]` is 25

#### Scenario: Backlinks are capped and counted

- **GIVEN** project `1` with an `owner` link to person `12`, mentioned by 23 other projects
- **WHEN** it is read
- **THEN** `links` holds 20 rows, the `owner` row first, then 19 `in` `mention` rows sorted by ref
- **AND** `link_counts["in:project:mention"]` is 23

#### Scenario: A complete read carries no counts

- **GIVEN** project `1` mentioned by one project and with no children
- **WHEN** it is read
- **THEN** `links` lists that project once and `link_counts` is absent

#### Scenario: A child still lists its parent

- **WHEN** a decision nested under project `1` is read
- **THEN** its `ancestors` ends with `{ref: "project/1", title: …}`
- **AND** `links` has no row for the containment

#### Scenario: A field link and a body mention of one target are two rows

- **GIVEN** decision `3` whose field `about` links project `85` "Acme" and whose body says `[[project/85|Acme]]`
- **WHEN** decision `3` is read
- **THEN** `links` holds `{ref: "project/85", title: "Acme", edge: "about", dir: "out"}` before `{ref: "project/85", title: "Acme", edge: "mention", dir: "out", text: "project/85|Acme"}`

#### Scenario: A waiting link keeps its text

- **GIVEN** a journal entry whose body says `[[project/999|the old plan]]` and no entity answers to it
- **WHEN** it is read
- **THEN** `links` holds `{ref: null, title: "project/999|the old plan", edge: "mention", dir: "out", text: "project/999|the old plan"}`

#### Scenario: Every link group keeps a share

- **GIVEN** a claim whose `about` links 22 projects and whose `depends_on` links 22 claims
- **WHEN** it is read
- **THEN** `links` holds 20 rows, among them `about` rows and `depends_on` rows

#### Scenario: An incoming mention is not hidden by outgoing ones

- **GIVEN** project `1` whose body mentions 25 projects, and project `2` that mentions project `1`
- **WHEN** project `1` is read
- **THEN** `links` holds the `in` `mention` row from project `2`

### Requirement: A long body reads as its lead and an outline

A plain `read` SHALL stay within 12,000 bytes: the UTF-8 bytes of the JSON response the client
receives, fields, ancestors, links and meta included. When the whole entity fits, the body SHALL
come back whole. Otherwise the body SHALL be its lead extended by whole sections (a body with
headings: it ends where a section starts, or inside the next section's own text by whole lines
up to its first sub-heading, the rest of that text then listed as line parts) or whole lines
(one without), as far as the budget holds it and the outline of the rest; `outline` SHALL list, one `{id, heading, level, chars}`
per section, what the body does not show; and `meta.truncated: true`. When nothing past the lead
fits, the body SHALL be the lead.

The lead SHALL NOT be empty for a body with any text: blank lines, thematic breaks, HTML
comments and a stray YAML block at its top SHALL be skipped; it SHALL be the text before the first section when that
holds prose, else the first paragraph(s) with the headings above them, at most 1,500 bytes, cut
at a paragraph boundary, else a line, else a word.

The outline SHALL fit the response: the deepest heading level SHALL fold into its parent while it
does not, and a body whose single level still does not fit SHALL be outlined as line parts.
A body with no headings SHALL be outlined as line parts whose ids are `lines:A-B`, cut at blank
lines where it can, each small enough to come back whole as a section. Text before the first
heading that the lead does not show SHALL be listed as line parts too. Every part of the body
SHALL be reachable by reading outline ids, and the ids of a section's own outline.

`read(ref, section=<id>)` SHALL return that section, budgeted the same way, as a section read:
`ref`, `type`, `id`, `title`, `section`, `meta.version` (and `meta.truncated` and `outline` when
it was cut), without `fields`, `ancestors`, `links` or `link_counts`. `section="*"` SHALL return
the whole entity with the whole body. Section ids SHALL be the same in every outline: those of
the whole body, deduplicated in document order. An unknown id SHALL fail `unknown_section` with
`details.section` and up to 20 valid ids in `details.allowed`.

#### Scenario: A short body comes back whole

- **WHEN** an entity whose body is `Short.` is read
- **THEN** `body` is `Short.`, `outline` is absent and `meta` has no `truncated`

#### Scenario: The budget counts the whole response, not the body alone

- **GIVEN** a project with a 10,000-byte body and twenty links whose titles are long
- **WHEN** it is read
- **THEN** the response is at most 12,000 bytes and its body is a lead and an outline

#### Scenario: A long body is its lead and an outline

- **GIVEN** a project whose body is `# Big` over 40 sections of 1,000 characters
- **WHEN** it is read
- **THEN** `body` starts with `# Big`, holds `part-0` and the next sections whole, and the response is at most 12,000 bytes
- **AND** `outline` lists the sections the body does not hold, in order, and `meta.truncated` is true

#### Scenario: A separator preamble is not a lead

- **GIVEN** a long body that opens with `---` and a blank line, then a `# title` and sections
- **WHEN** it is read
- **THEN** `body` does not start with `---` and holds prose

#### Scenario: A body that is one table leads with its first rows

- **GIVEN** a body of one markdown table of 300 long rows and no headings
- **WHEN** it is read
- **THEN** `body` is the table's header and as many rows as fit, cut at a row
- **AND** `outline` is line parts that together cover the rest of the table, each read back whole within 12,000 bytes

#### Scenario: Every heading is reachable

- **GIVEN** a body of several thousand words under many headings, three levels deep
- **WHEN** it is read, and each outline id is read, and each id in those outlines
- **THEN** every heading of the body was returned as some read's `section`

#### Scenario: One section by its id

- **WHEN** the same project is read with `section="part-7"`
- **THEN** `body` starts with `## Part 7` and does not contain `## Part 8`
- **AND** the result carries `section="part-7"` and `meta.version`, and no `fields`, `ancestors`, `links` or `link_counts`

#### Scenario: The star is the whole entity

- **WHEN** the project is read with `section="*"`
- **THEN** `body` is the whole body and `fields` and `links` are present

#### Scenario: A section's outline names ids as the whole body does

- **GIVEN** a long body with `### Notes` under `## A` and again under `## B`
- **WHEN** section `b` is read
- **THEN** its outline (or its body) holds the second `Notes`, named `notes-2` in the outline, and reading `notes-2` returns it

#### Scenario: An unknown section is refused with a hint

- **WHEN** the project is read with `section="nope"`
- **THEN** it fails `unknown_section` with 20 ids in `details.allowed`, `big` and `part-0` first

#### Scenario: A body under one big heading fills with its lines

- **GIVEN** a call whose body is a summary line, then `## Transcript` over 200 long lines
- **WHEN** it is read
- **THEN** its body holds the summary, the heading and the first transcript lines, more than 8,000 bytes
- **AND** `outline` is line parts covering the rest of the transcript

#### Scenario: A cut read uses its room

- **GIVEN** a project whose body is `# Big` over 40 sections of 1,000 characters
- **WHEN** it is read
- **THEN** its body is more than 1,500 bytes and holds whole sections only

### Requirement: A read shows a kind's defaults, and sending them back writes nothing

`read` SHALL return the effective fields: each field with a declared default that the entity
leaves out SHALL appear in `fields` with its default value, and its name SHALL be listed in
`meta.defaulted`. An authored value SHALL NOT be listed, and absence SHALL be tested as
`lean_wire.is_empty` (so `0` and `false` are authored). The graph index SHALL record the same
effective values, from the same function. `update` SHALL drop a field that is defaulted on disk
and sent with exactly its default value, so a read sent back unchanged still writes nothing. A
version conflict's `current` SHALL carry the effective fields too.

#### Scenario: A left-out default is shown and marked

- **GIVEN** a project created without `status` or `horizon`, whose kind defaults them to `scoping` and `bounded`
- **WHEN** it is read
- **THEN** `fields.status` is `scoping`, `fields.horizon` is `bounded`, and `meta.defaulted` is `["status", "horizon"]`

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

### Requirement: Read returns the entity: fields, body, meta and relations

The system SHALL, on `read(ref, section?)`, return
`{ref, type, id, title, ancestors, fields, body, meta, outline?, links, link_counts?}`:

- `ref` is `type/id`, whatever name the caller addressed it by (mcp-surface);
- `ancestors` is the containment chain, root first, each `{ref, title}` with titles from the
  graph index; its last element is the parent; empty for a top-level entity; a cycle or a chain
  past the containment depth bound ends it, never fails the read. There is no separate `parent`
  key;
- `fields` is the entity's effective fields ("A read shows a kind's defaults"), excluding
  `title` and every server-owned key; a link field value is `{ref, title}`, `ref` null while the
  link waits for its target. A plain read SHALL leave out `extra` (what a migration kept and no
  kind declares) and name it in `omitted_fields`; `section="*"` SHALL include it;
- `body` is budgeted, and `outline` present when it was cut ("A long body reads as its lead and
  an outline");
- `meta` is the typed server-owned envelope (`created`, `updated`, `version`, `attachments`,
  `projection` when the kind projects, `defaulted`, `truncated`);
- `links` and `link_counts` are as "A read lists at most twenty links each way" says.

A read of one named section is the exception: it carries `section` and leaves out `ancestors`,
`fields`, `links` and `link_counts` ("A long body reads as its lead and an outline").

`meta.version` is the content-hash token a later `update` passes as `version`. A missing
entity fails `not_found`; an entity whose stored document does not parse fails
`entity_unreadable`.

#### Scenario: Read returns the documented shape

- **GIVEN** project `136` titled "Acme Rollout" with `status: open` and an `owner` link to person `12` "Robin Vale"
- **WHEN** `read(ref="project/136")` is called
- **THEN** the result has `ref="project/136"`, `title="Acme Rollout"`, `fields` holding `"status": "open"` and `"owner": {"ref": "person/12", "title": "Robin Vale"}`, a `links` row `{ref: "person/12", title: "Robin Vale", edge: "owner", dir: "out"}`, and a non-empty `meta.version`
- **AND** it has no `path`, `frontmatter`, `uri`, `parent`, `backlinks`, `outgoing` or `section` member

#### Scenario: Read includes backlinks

- **GIVEN** project `136` exists and `adr/1` titled "Use DuckDB" has a `project` field linking to it
- **WHEN** `read(ref="project/136")` is called
- **THEN** `links` contains `{ref: "adr/1", title: "Use DuckDB", edge: "project", dir: "in"}`

#### Scenario: A nested entity carries its breadcrumb

- **GIVEN** register item `7` inside register `2`, which is inside project `85` titled "Acme"
- **WHEN** `read(ref="register_item/7")` is called
- **THEN** `ancestors` is `[{ref: "project/85", title: "Acme"}, {ref: "register/2", title: …}]`
- **AND** the result has no `parent` key

#### Scenario: A neighbour joined by two edges is listed once

- **GIVEN** a decision nested under `project/136` whose body also mentions `[[project/136]]`
- **WHEN** the project and the decision are read
- **THEN** the project's `links` hold the decision once, as an `in` `mention` row
- **AND** the decision's `links` hold `project/136` once, as an `out` `mention` row, and its `ancestors` end with `project/136`

#### Scenario: Read of missing entity returns typed error

- **WHEN** `read(ref="project/nonexistent")` is called
- **THEN** the call fails with code `not_found`

#### Scenario: Read of an unparseable entity returns typed error

- **GIVEN** the stored document of `project/136` has an unclosed frontmatter fence
- **WHEN** `read(ref="project/136")` is called
- **THEN** the call fails with code `entity_unreadable`, `details.ref == "project/136"` and a one-line `details.cause`

#### Scenario: extra waits for the star

- **GIVEN** project `1` with `extra: {k_source: "Projects/001-x"}`
- **WHEN** it is read, and read with `section="*"`
- **THEN** the plain read has no `extra` in `fields` and `omitted_fields` is `["extra"]`
- **AND** the star read has `fields.extra` and no `omitted_fields`

### Requirement: Reparenting is an update

`update(ref, version, parent=…)` SHALL place the entity under the new `parent` (a ref or a
name): it re-resolves the file pattern for the new location and renames atomically (the file,
or the folder for folder-rooted entities), within the same write that applies any other change
the call names, emitting one audit entry. Cross-device renames fall back to copy-and-delete
with an explicit audit marker. Reparenting is **id-preserving**: it changes where an entity sits
in the tree, never its `id` or `ref`; there is no way to change an id through `update`, and
because links are id-anchored, reparenting rewrites **no** referrers. The parent SHALL be
checked against the kind's placement and composition as on create. The result SHALL carry no
old or new path; the old location is visible to operators through history and
`a2kay admin locate`.

#### Scenario: Relocate under a new parent preserves id and links

- **GIVEN** a decision `decision/40` under project `85`, linked from 3 notes
- **WHEN** `update(ref="decision/40", version=…, parent="project/90")` is called
- **THEN** a subsequent `read(ref="decision/40")` returns `ancestors` ending with `project/90`
- **AND** all 3 inbound links still resolve and no referrer was rewritten
- **AND** the result carries `ref="decision/40"` and no path

#### Scenario: update cannot change an id

- **WHEN** the `update` tool's input schema is inspected
- **THEN** it has `ref` and `parent` and no `id`, `new_id`, `new_path` or `path` property

### Requirement: A retried create returns the first entity

The system SHALL fingerprint each created entity: a hash over its type, its parent's ref, its
fields without server-owned keys in canonical form, its normalized body, and the `sha256` of
any attached bytes, recorded in the derived graph index (rebuilt from the vault, no new state
file). A `create` whose fingerprint equals that of an entity of the same type whose `created`
stamp is less than 15 minutes old SHALL write nothing — no file, commit or change event — and
SHALL return that entity: `{ref, version, changed: false, warnings}` with a warning that begins
`deduplicated:` and names the ref. A `create` with an explicit `id` that is taken by an entity
with the same fingerprint SHALL be the same no-op. Any other create SHALL proceed, including an
identical one after the window.

#### Scenario: A retry after a timeout makes no twin

- **GIVEN** `create(type="capture", title="Call Robin about the Fabrikam quote")` succeeded as `capture/41`, and the client timed out before it saw the result
- **WHEN** the client sends the same call again two minutes later
- **THEN** the result is `ref="capture/41"`, `changed=false` and a warning beginning `deduplicated:`
- **AND** no `capture/42` exists and no commit was made

#### Scenario: A repeat after the window is a new entity

- **GIVEN** the same `capture/41`, created 20 minutes ago
- **WHEN** the same create is sent
- **THEN** a new capture is created

#### Scenario: Different content is a different entity

- **WHEN** a create within the window differs from `capture/41` in one field or in its body
- **THEN** a new capture is created

### Requirement: Only the store stamps created and updated

The system SHALL stamp an entity's lifecycle timestamps `created` and `updated`. They are part of the entity's meta, never its fields, and SHALL be set only by the entity store — never required of, and never taken from, an ordinary field write. Timestamps use the ISO-8601 UTC form produced by the shared `now_iso()` helper.

On create the store MUST set `updated` to the current time and set `created` to the current time; no verb takes a `created` value. On a write that changes the entity the store MUST set `updated` to the current time and MUST NOT modify `created`. A write that changes nothing MUST NOT move `updated`.

When the entity's file is changed outside a2kay (an editor, a `git pull`) and the change is observed by the vault watcher, the store MUST set `updated` to the time of the observed change, and MUST set `created` to that time when the file carries none. This stamp SHALL itself be a write that refreshes the derived indexes, so the watcher's observation of the stamp finds no further change and does not stamp again.

#### Scenario: Create stamps both timestamps

- **WHEN** `entity.create(type="note", slug="a", frontmatter={"title": "A"})` is called
- **THEN** the created entity's meta carries a `created` and an `updated` timestamp
- **AND** the written file carries both, as ISO-8601 UTC strings

#### Scenario: Update bumps updated but preserves created

- **GIVEN** an entity created earlier with `created = 2026-04-23T00:00:00Z`
- **WHEN** `entity.update` changes its body
- **THEN** `created` is still `2026-04-23T00:00:00Z`
- **AND** `updated` is refreshed to the current time

#### Scenario: A no-op skip does not bump updated

- **GIVEN** an entity
- **WHEN** `entity.update` writes values equal to the stored ones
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

### Requirement: Update edits the body by exact text

`update` SHALL accept `edits`, a non-empty list of `{old_string, new_string, replace_all}`
(`replace_all` defaults to false), and apply them in order to the entity's current body after
the version check. Each `old_string` SHALL be non-empty and SHALL occur in the body as the
preceding edits left it exactly once, or at least once when `replace_all` is true, in which case
every occurrence is replaced. An edit that matches nothing, or more than once without
`replace_all`, SHALL fail `invalid_argument` with `details.argument == "edits"`, `details.index` and
`details.found`, and nothing written; the edits SHALL apply all or none. `edits` together with `body` SHALL fail
`invalid_argument`. The result of the edits is written as `body` would be, with the same
validation, events and result.

#### Scenario: One edit changes one passage

- **GIVEN** `note/1` whose body is "Alpha.\n\nBeta.\n"
- **WHEN** `update(ref="note/1", version=…, edits=[{old_string: "Beta.", new_string: "Gamma."}])` is called
- **THEN** the body is "Alpha.\n\nGamma.\n" and the result reports `changed=true`

#### Scenario: An ambiguous edit is refused

- **GIVEN** a body containing "TODO" twice
- **WHEN** an edit with `old_string: "TODO"` and no `replace_all` is sent
- **THEN** it fails `invalid_argument` with `details.found == 2` and the body is unchanged

#### Scenario: A failed later edit writes nothing

- **WHEN** `edits` holds a matching first edit and a second edit that matches nothing
- **THEN** it fails `invalid_argument` with `details.index == 1` and the body is unchanged

#### Scenario: A stale version is a conflict before any edit

- **WHEN** `edits` are sent with a version the entity has moved past
- **THEN** it fails `version_conflict`, whatever the edits would have matched

### Requirement: A body write needs a read of the whole body

A read that returns less than the whole body — a plain read cut to its lead and outline, or any
`section=<id>` read — SHALL return its version with the suffix `~part`; a read that returns the
whole body (it fits, or `section="*"`) SHALL return the bare version. `update` with `body` and a
`~part` version SHALL fail `invalid_argument` (`details.argument == "body"`, `details.reason ==
"partial_read"`), `force` included, and write nothing. Every other write
(`fields`, `add`, `remove`, `title`, `parent`, `edits`, `delete`) SHALL accept a `~part` version as the
bare one. A write that took a `~part` version and did not send `body` SHALL return its new
version with `~part`.

#### Scenario: A body sent back after a cut read is refused

- **GIVEN** an entity whose body is over the read budget
- **WHEN** a plain read is taken and `update(body=<the read's body>, version=<its version>)` is called
- **THEN** it fails `invalid_argument` with `details.reason == "partial_read"`, naming `section='*'` and `edits`, and the body is unchanged

#### Scenario: Edits after a cut read succeed

- **GIVEN** the same entity and the `~part` version of its plain read
- **WHEN** `update(edits=[…])` is called with that version
- **THEN** the edit applies and the result's version ends in `~part`

#### Scenario: A whole read allows a body write

- **WHEN** `read(section="*")` is taken and its version is sent with `body`
- **THEN** the body is replaced

### Requirement: A write may not add a broken body link

create and update SHALL refuse a body that adds a `[[…]]` link (outside code spans, read as the
graph index reads it) binding to no entity or to several: `validation_failed`, one
`link_not_found` finding per link carrying `text` and `candidates` — the entities several answer
to, or the near names — as `{ref, title}`, never an entity the caller may not see. A link the
entity's stored body already holds is not checked again. A link naming the entity being written
(its title, an alias, its id or `type/id`) binds. Body mentions keep `[[…]]` as their syntax and
are stored as written.

#### Scenario: A mention of nothing is refused with near names

- **GIVEN** `project/1` is titled `Alpha`
- **WHEN** a project is created with body `See [[Alpa]]`
- **THEN** it fails `validation_failed` with a `link_not_found` finding, `text == "Alpa"`, candidates `project/1`, and nothing is created

#### Scenario: An ambiguous mention lists its candidates

- **GIVEN** a project and a decision both titled `Alpha`
- **WHEN** an entity is written with body `See [[Alpha]]`
- **THEN** it fails `validation_failed`, the finding listing both as candidates

#### Scenario: An old broken link does not block a write

- **GIVEN** an entity whose stored body holds `[[Alpha]]`, which names nothing
- **WHEN** it is updated with fields only, or with an edit elsewhere in the body
- **THEN** the update succeeds

#### Scenario: A link in code is not a link

- **WHEN** a body holds `` `[[Nothing]]` ``
- **THEN** the write succeeds

### Requirement: A rename keeps the old title a link names

An update that changes an entity's title SHALL add the old title to its `aliases` when a `[[…]]`
link naming the old title points at it, and SHALL NOT add one otherwise.

#### Scenario: A linked old title becomes an alias

- **GIVEN** `project/2`'s body holds `[[Alpha]]`, bound to `project/1` titled `Alpha`
- **WHEN** `project/1` is renamed `Gamma`
- **THEN** its `aliases` are `["Alpha"]` and the link still binds to it

#### Scenario: A rename nothing links to adds no alias

- **WHEN** an entity nothing links to is renamed
- **THEN** it has no `aliases`

### Requirement: A line too long for one part is read in parts of its characters

When an outline would list a line part holding a single line longer than one part's budget, the
outline SHALL instead list that line cut at word breaks into parts `lines:N:A-B` — characters `A`
(0-based) to `B` (excluded) of body line `N` — each within one part's budget, together covering the
line. `read(ref, section="lines:N:A-B")` SHALL return those characters whole. An id outside the line
SHALL fail as an unknown section.

#### Scenario: A raw transcript line is read to its end

- **GIVEN** a body whose `## Transcript` section is one line of 60,000 characters with a fact near its end
- **WHEN** an agent reads the section and then each id its outlines list
- **THEN** every part comes back whole within its budget and one of them holds the fact

### Requirement: A move changes the version

A move (`update(parent=…)`) SHALL write a new `updated` stamp, later than the one before even within
the same second, so the entity's version changes and a writer holding the version from before the
move is refused `version_conflict`.

#### Scenario: A stale writer after a move
- **GIVEN** a claim read at version `v`, then moved to another project
- **WHEN** an update is sent with `v`
- **THEN** it fails `version_conflict`

### Requirement: A partial read's version is a sealed token

A read that does not show the whole body SHALL return as its version a token ending `~part` that is
not the entity's version with a suffix: removing `~part` SHALL NOT yield a version the server
accepts. `update` and `delete` SHALL accept the token as the current version for any change except a
whole `body`.

#### Scenario: Stripping the suffix does not unlock a body replace
- **GIVEN** a cut read of a long note, version `t~part`
- **WHEN** `update(version="t", body=…)` is called
- **THEN** it fails `version_conflict` and the body is unchanged

### Requirement: A deleted slug id is not given out again

A delete of an entity of a slug-named kind SHALL record its id in `.a2kay/retired-ids.json`, committed
with the delete. A create that mints a slug from the title SHALL skip every recorded one, appending
`-2`, `-3`… A create with an explicit `id` that a deleted entity held SHALL fail `id_exists`.

#### Scenario: A namesake gets another id
- **GIVEN** signal `vendor-blog-post` was deleted
- **WHEN** a signal titled "Vendor blog post" is created with no id
- **THEN** its ref is `signal/vendor-blog-post-2`

#### Scenario: The old id is refused
- **WHEN** a signal is created with `id="vendor-blog-post"`
- **THEN** it fails `id_exists`

### Requirement: A title is one line

`create` and `update` SHALL refuse a `title` holding a line break, `invalid_argument` naming `title`.

#### Scenario: A two-line title
- **WHEN** a capture is created titled "first\nsecond"
- **THEN** the create is refused and nothing is written

### Requirement: A same-title create warns

A create SHALL succeed and carry a `same_title:` warning naming the other entities of the same kind
whose title is the same, ignoring case.

#### Scenario: A second capture titled "Same"
- **GIVEN** a capture titled "Same"
- **WHEN** another capture titled "Same" is created
- **THEN** it is created with a `same_title:` warning naming the first

### Requirement: A capture is stamped on arrival

A create of a kind that declares `arrived_at` SHALL set it to the create time when the caller gives none.

#### Scenario: A capture created with no arrival time
- **WHEN** a capture is created without `arrived_at`
- **THEN** a read shows `arrived_at`
