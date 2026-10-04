## MODIFIED Requirements

### Requirement: Create entity resolves file pattern from schema

The system SHALL, on `create(type, title, id?, parent?, fields?, body?, attach?)`, resolve where the
entity is stored from the registered type's `file_pattern`, the entity's `id`, its `parent`,
and a slug the file store derives from the `title` — the caller never supplies a slug,
a path or free-form pattern arguments. It SHALL write atomically, invoke `on_create_emit`
companions, resolve any pending references whose target matches the new entity, and emit an
audit log entry. When `id` is omitted and the type's `file_pattern` carries a numeric `{id}` or
`{n}` placeholder, the system SHALL **auto-mint** the id as `max(existing numeric id for this
type across the whole vault) + 1` (vault-global, never per-parent), minted inside the
single-writer scope, and SHALL return it in the result's `ref`. A type with no numeric
placeholder and no supplied `id` takes its id from the derived slug; with neither an `id` nor a
title to derive one from, the call SHALL fail `id_required`. An `id` already taken SHALL fail
`id_exists` with `details.ref`. A `fields` key naming a server-owned value (`type`, `id`,
`created`, `updated`, `attachments`, `projection_status`, `projection`) SHALL fail
`server_owned_key`. There is no separate `next_id` verb.

The result SHALL be `{ref, version, changed, warnings, emitted}` where `emitted` lists the
companions created as refs. It SHALL carry no path.

The `{n}` placeholder SHALL NOT be filled with the id. It is the entity's position among the
files already in its target folder, filled as described in "A `{n}` is a position in the
parent's folder".

#### Scenario: Project create produces folder + README + timeline

- **GIVEN** `project` type is registered with `file_pattern="Projects/{id:03}-{slug}/README.md"` and `on_create_emit=["timeline"]`
- **WHEN** `create(type="project", id="137", title="Example")` is called
- **THEN** the file `Projects/137-example/README.md` exists with the given title and the project template body
- **AND** the timeline companion exists beside it
- **AND** the result is `ref="project/137"` with the timeline companion's ref in `emitted` and no path

#### Scenario: Create with id collision fails

- **GIVEN** an entity `project/137` already exists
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

#### Scenario: Create takes no storage arguments

- **WHEN** the `create` tool's input schema is inspected
- **THEN** it has no `slug`, `args`, `frontmatter`, `path` or `file_path` property

#### Scenario: A slug-named create with only a title mints its id from the title

- **GIVEN** `note` type with `file_pattern="Notes/{slug}.md"`
- **WHEN** `entity.create(type="note", frontmatter={"title": "Robin Vale Intro"})` is called with no `id` and no `slug`
- **THEN** the note is created with id `robin-vale-intro` at `Notes/robin-vale-intro.md`

#### Scenario: A slug-named create with nothing to name it by is refused

- **GIVEN** `note` type with `file_pattern="Notes/{slug}.md"`
- **WHEN** `entity.create(type="note", frontmatter={"status": "draft"})` is called with no `id`, `slug` or `title`
- **THEN** the call fails with reason `id_required` and no file is written

### Requirement: Update preserves untouched fields

The system SHALL, on `update(ref, title?, fields?, unset?, body?, if_version?, force?, attach?)`, merge
the supplied `fields` into the entity's existing fields (fields not named are preserved), remove
every field named in `unset`, replace the title only if `title` is supplied and the body only if `body` is supplied, and emit an audit log
entry. A field named in both `fields` and `unset` SHALL fail `invalid_argument`
(`details.argument == "unset"`) before any write. A server-owned key in `fields` or `unset`
SHALL fail `server_owned_key`. An entity whose stored document does not parse SHALL fail the
update with `entity_unreadable` and SHALL NOT be overwritten. Updates run through validation and may produce warnings without blocking. When
`if_version` is supplied and does not match, the call SHALL fail `version_conflict` carrying the
current entity (error-catalogue); `force` bypasses the check. The result SHALL be
`{ref, version, changed, warnings}` with the new post-write version.

#### Scenario: Partial frontmatter update preserves other keys

- **GIVEN** entity `project/136` has title "X" and fields `{status: "open", owner: "Robin Vale"}`
- **WHEN** `update(ref="project/136", fields={"status": "closed"})` is called
- **THEN** its title is still "X" and its fields become `{status: "closed", owner: "Robin Vale"}`

#### Scenario: unset removes a field

- **GIVEN** the same entity
- **WHEN** `update(ref="project/136", unset=["owner"])` is called
- **THEN** `owner` is gone, the title and `status` are unchanged, and the result reports `changed=true`

#### Scenario: A field both set and unset is refused

- **WHEN** `update(ref="project/136", fields={"owner": "Sam Okoro"}, unset=["owner"])` is called
- **THEN** it fails with `invalid_argument` and nothing is written

#### Scenario: Update of an unparseable entity leaves it alone

- **GIVEN** the stored document of `project/136` holds frontmatter that is not a mapping
- **WHEN** `update(ref="project/136", fields={"status": "closed"})` is called
- **THEN** the call fails with code `entity_unreadable`
- **AND** the stored bytes are unchanged

### Requirement: Delete refuses if required-relation incoming

The system SHALL, on `delete(ref, if_version?, force?)`, check whether other entities reference
this entity via `required_relations`. If any do, the call fails with `referenced_required`,
`details.referrers` listing the referrers as refs, unless the caller passes `force=true`, which proceeds with
deletion and surfaces all dangling references as warnings on the next vault validation. When
`if_version` is supplied it is enforced before deletion. The result SHALL be
`{ref, dangling_referrers}`, the referrers as refs.

#### Scenario: Delete blocked by required relation

- **GIVEN** a project `136` exists
- **AND** an ADR `adr/7` has field `project` linking to it (required relation per ADR schema)
- **WHEN** `delete(ref="project/136")` is called without `force`
- **THEN** the call fails with code `referenced_required`, `details.referrers` listing `adr/7`

#### Scenario: Force delete proceeds and dangles refs

- **WHEN** `delete(ref="project/136", force=true)` is called in the same setup
- **THEN** the project is removed and the result lists `adr/7` in `dangling_referrers`
- **AND** the ADR's `project` link becomes a waiting reference

### Requirement: Move re-resolves file pattern atomically

The system SHALL, on `move(ref, parent, if_version?, force?)`, place the entity under the new
`parent` (a `type/id` ref): it re-resolves the file_pattern for the new location and renames
atomically (the file, or the folder for folder-rooted entities), emitting one audit entry. When
`if_version` is supplied it is enforced against the moved entity before the rename. `move` is
**reparent-only and id-preserving**: it changes where an entity sits in the tree, never its
`id` or `ref`. It has no `new_id` parameter, and because links are id-anchored and the id does
not change, `move` rewrites **no** referrers. The result SHALL be `{ref, version, changed,
warnings}` and SHALL carry no old or new path; the old location is visible to operators through
history and `a2kay admin locate`.

#### Scenario: Relocate under a new parent preserves id and links

- **GIVEN** a decision `decision/40` under project `85`, linked from 3 notes
- **WHEN** `move(ref="decision/40", parent="project/90")` is called
- **THEN** a subsequent `read(ref="decision/40")` returns `parent="project/90"`
- **AND** all 3 inbound links still resolve and no referrer was rewritten
- **AND** the result carries `ref="decision/40"` and no path

#### Scenario: Move does not accept an id change

- **WHEN** the `move` tool's input schema is inspected
- **THEN** it has `ref` and `parent` and no `new_id`, `new_path` or `path` property

### Requirement: A write names the keys it changes

A caller SHALL change an entity by naming the fields to set (`fields`), the fields to remove
(`unset`), and optionally a new body. A caller SHALL NOT assemble a complete field mapping in
order to change one field.

The store SHALL merge field by field. The file storage SHALL apply the change to the document it
reads (read, patch, write), so author comments, key order and keys the entity model does not
carry survive in the parts of the stored document the write did not name.

#### Scenario: Setting one key preserves a comment on another

- **GIVEN** an entity whose stored `status` key carries a `# set by hand` comment above it
- **WHEN** `update` sets only the title
- **THEN** the stored file still carries the comment, and `status` is unchanged

#### Scenario: Removing a key leaves the rest intact

- **GIVEN** an entity with fields `stage`, `status` and `owner`
- **WHEN** `update` is called with `unset=["owner"]`
- **THEN** `owner` is gone and `stage` and `status` are unchanged

#### Scenario: An unreadable timestamp survives a write

- **GIVEN** an entity whose stored `created` is `sometime in spring`, which is no timestamp
- **WHEN** `update` sets `status`
- **THEN** the entity's `meta` reports no `created`, and the stored document still carries `created: sometime in spring`

### Requirement: The listing verb and the graph query agree

`entity.list` (CLI and job spoke) and `query` SHALL return the same rows for the same type,
including the same id for every entity. Each row SHALL be `{ref, type, id, title}` — no path and
no URI. Where an entity's frontmatter id and its path-derived id disagree, both verbs SHALL
report the path-derived one, per ADR 0032.

#### Scenario: Both verbs report the same rows

- **GIVEN** several entities of one type
- **WHEN** both verbs are asked for that type
- **THEN** they return the same set of `ref`/`type`/`id`/`title` rows

#### Scenario: A padded folder reports the folder's id

- **GIVEN** an entity in a folder named `085` whose frontmatter declares `id: 85`
- **WHEN** either verb lists that type
- **THEN** both report the canonical id `85`, derived from the path

## REMOVED Requirements

### Requirement: Read returns frontmatter, body, and resolved relations

**Reason**: The read shape moves off storage: no `path`, no `frontmatter`, no `uri`. Replaced by
"Read returns the entity: fields, body, meta and relations".
**Migration**: `read(type="project", id="136")` becomes `read(ref="project/136")`;
`frontmatter` → `fields` (plus `title`, `parent` at the top level); `version` → `meta.version`;
`uri` → `ref`; `path` → `a2kay admin locate` (CLI, operators only).

## ADDED Requirements

### Requirement: Read returns the entity: fields, body, meta and relations

The system SHALL, on `read(ref)`, return exactly
`{ref, type, id, parent, title, fields, body, meta, backlinks, outgoing}`:

- `ref` is `type/id`; `parent` is the parent's ref or null;
- `fields` is the entity's authored fields, excluding `title` and every server-owned key;
  a link field value is `{ref, title}`, `ref` null while the link waits for its target;
- `meta` is the typed server-owned envelope (`created`, `updated`, `version`, `attachments`,
  `projection` when the kind projects);
- `backlinks` and `outgoing` are refs from the graph index.

`meta.version` is the content-hash token usable as `if_version` on a later write. A missing
entity fails `not_found`; an entity whose stored document does not parse fails
`entity_unreadable`.

#### Scenario: Read returns the documented shape

- **GIVEN** project `136` titled "Acme Rollout" with `status: open` and an `owner` link to person `12` "Robin Vale"
- **WHEN** `read(ref="project/136")` is called
- **THEN** the result has `ref="project/136"`, `title="Acme Rollout"`, `fields={"status": "open", "owner": {"ref": "person/12", "title": "Robin Vale"}}`, and a non-empty `meta.version`
- **AND** it has no `path`, `frontmatter` or `uri` member

#### Scenario: Read includes backlinks

- **GIVEN** project `136` exists and `adr/1` has a `project` field linking to it
- **WHEN** `read(ref="project/136")` is called
- **THEN** `backlinks` contains `adr/1`

#### Scenario: Read of missing entity returns typed error

- **WHEN** `read(ref="project/nonexistent")` is called
- **THEN** the call fails with code `not_found`

#### Scenario: Read of an unparseable entity returns typed error

- **GIVEN** the stored document of `project/136` has an unclosed frontmatter fence
- **WHEN** `read(ref="project/136")` is called
- **THEN** the call fails with code `entity_unreadable`, `details.ref == "project/136"` and a one-line `details.cause`
