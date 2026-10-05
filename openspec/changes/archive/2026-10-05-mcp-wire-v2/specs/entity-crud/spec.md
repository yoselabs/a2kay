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
the id as `max(existing numeric id for this type across the whole vault) + 1` (vault-global,
never per-parent), minted inside the single-writer scope, and SHALL return it in the result's
`ref`. A type with no numeric placeholder is slug-named: with no `id`, its id is minted as the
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

### Requirement: Update preserves untouched fields

The system SHALL, on `update(ref, version, title?, parent?, fields?, unset?, body?, force?,
attach?)`, merge the supplied `fields` into the entity's existing fields (fields not named are
preserved; inline-item lists merge by key), remove every field named in `unset`, replace the
title only if `title` is supplied and the body only if `body` is supplied, place the entity
under `parent` when it is supplied ("Reparenting is an update"), and emit an audit log entry.
A field named in both `fields` and `unset` SHALL fail `invalid_argument`
(`details.argument == "unset"`) before any write. A server-owned key in `fields` or `unset`
SHALL fail `server_owned_key`. An entity whose stored document does not parse SHALL fail the
update with `entity_unreadable` and SHALL NOT be overwritten. Updates run through validation and
may produce warnings without blocking. `version` is required and enforced per the
optimistic-concurrency capability (a stale token fails `version_conflict` carrying the current
entity; `force` bypasses). The result SHALL be `{ref, version, changed, warnings}` with the new
post-write version.

#### Scenario: Partial frontmatter update preserves other keys

- **GIVEN** entity `project/136` has title "X" and fields `{status: "open", owner: "Robin Vale"}`
- **WHEN** `update(ref="project/136", version=…, fields={"status": "closed"})` is called
- **THEN** its title is still "X" and its fields become `{status: "closed", owner: "Robin Vale"}`

#### Scenario: unset removes a field

- **GIVEN** the same entity
- **WHEN** `update(ref="project/136", version=…, unset=["owner"])` is called
- **THEN** `owner` is gone, the title and `status` are unchanged, and the result reports `changed=true`

#### Scenario: A field both set and unset is refused

- **WHEN** `update(ref="project/136", version=…, fields={"owner": "Sam Okoro"}, unset=["owner"])` is called
- **THEN** it fails with `invalid_argument` and nothing is written

#### Scenario: Update of an unparseable entity leaves the file alone

- **GIVEN** the stored document of `project/136` holds frontmatter that is not a mapping
- **WHEN** `update(ref="project/136", version=…, fields={"status": "closed"})` is called
- **THEN** the call fails with code `entity_unreadable`
- **AND** the stored bytes are unchanged

### Requirement: Delete refuses if required-relation incoming

The system SHALL, on `delete(ref, version?, force?)`, check whether the entity still contains
children — entities that link to it and whose kind is listed in its kind's `children:`. If any
do, the call fails `referenced_required`, `details.referrers` listing them as refs, unless the
caller passes `force=true`, which proceeds with deletion and surfaces all dangling references
as warnings on the next vault validation. When `version` is supplied it is enforced per the
optimistic-concurrency capability before deletion. The result SHALL be
`{ref, dangling_referrers}`, the referrers as refs.

#### Scenario: Delete blocked by required relation

- **GIVEN** a project `136` exists
- **AND** an ADR `adr/7` links to it and is its child (its kind is listed in the project's `children:`)
- **WHEN** `delete(ref="project/136")` is called without `force`
- **THEN** the call fails with code `referenced_required`, `details.referrers` listing `adr/7`

#### Scenario: Force delete proceeds and dangles refs

- **WHEN** `delete(ref="project/136", force=true)` is called in the same setup
- **THEN** the project is removed and the result lists `adr/7` in `dangling_referrers`
- **AND** the ADR's link to the project becomes a waiting reference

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
ordered: link-field edges before `mention`, then `out` before `in`, then by `edge`, then by
`ref`; at most 20 rows, so the cap drops mentions first. Whenever a link is left out — a child or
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

### Requirement: A long body reads as its lead and an outline

`read` SHALL return a body of at most 24,000 characters whole. A longer body SHALL be returned
as its lead (the text before its first section; for a body that is one top heading over
sections, that heading's line) with `outline`, one `{id, heading, level, chars}` per section,
and `meta.truncated: true`. A body with too few headings SHALL be split at blank lines into
parts whose ids are `lines:A-B`. `read(ref, section=<id>)` SHALL return that section, itself
budgeted the same way; `section="*"` SHALL return the whole body. Section ids SHALL be the same
in every outline: those of the whole body, deduplicated in document order. An unknown id SHALL
fail `unknown_section` with `details.section` and up to 20 valid ids in `details.allowed`.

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
- **THEN** it fails `unknown_section` with 20 ids in `details.allowed`, `big` and `part-0` first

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

## REMOVED Requirements

### Requirement: Read returns frontmatter, body, and resolved relations

**Reason**: The read shape moves off storage: no `path`, no `frontmatter`, no `uri`. Replaced by
"Read returns the entity: fields, body, meta and relations".
**Migration**: `read(type="project", id="136")` becomes `read(ref="project/136")`;
`frontmatter` → `fields` (plus `title` at the top level); `parent` → the last of `ancestors`;
`backlinks` + `outgoing` → `links`; `version` → `meta.version`; `uri` → `ref`; `path` → `a2kay admin locate` (CLI, operators only).

### Requirement: Move re-resolves file pattern atomically

**Reason**: `move` is merged into `update`: one write verb changes an entity, including where
it sits. Replaced by "Reparenting is an update".
**Migration**: `move(type="decision", id="40", new_parent="project/90")` becomes
`update(ref="decision/40", version=…, parent="project/90")`. Jobs call
`ctx.update(..., parent=…)`; no bundled job called `ctx.move`.

## ADDED Requirements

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
  link waits for its target;
- `body` is budgeted, and `outline` present when it was cut ("A long body reads as its lead and
  an outline");
- `meta` is the typed server-owned envelope (`created`, `updated`, `version`, `attachments`,
  `projection` when the kind projects, `defaulted`, `truncated`);
- `links` and `link_counts` are as "A read lists at most twenty links each way" says.

`meta.version` is the content-hash token a later `update` passes as `version`. A missing
entity fails `not_found`; an entity whose stored document does not parse fails
`entity_unreadable`.

#### Scenario: Read returns the documented shape

- **GIVEN** project `136` titled "Acme Rollout" with `status: open` and an `owner` link to person `12` "Robin Vale"
- **WHEN** `read(ref="project/136")` is called
- **THEN** the result has `ref="project/136"`, `title="Acme Rollout"`, `fields` holding `"status": "open"` and `"owner": {"ref": "person/12", "title": "Robin Vale"}`, a `links` row `{ref: "person/12", title: "Robin Vale", edge: "owner", dir: "out"}`, and a non-empty `meta.version`
- **AND** it has no `path`, `frontmatter`, `uri`, `parent`, `backlinks` or `outgoing` member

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
