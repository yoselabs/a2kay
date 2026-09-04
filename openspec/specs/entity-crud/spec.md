# entity-crud Specification

## Purpose
The core write path over the vault: create, read, update, delete, move, and list, with the file pattern resolved from the type's schema rather than chosen by the caller. Reads return frontmatter, body, and resolved relations; updates preserve fields nobody touched; deletes refuse when a required relation still points in; moves re-resolve the file pattern atomically. Every committed write stamps timestamps, self-declares its type in frontmatter, and publishes a `ChangeEvent`, which is what makes the rest of the system reactive.

## Requirements
### Requirement: Create entity resolves file pattern from schema

The system SHALL, on `entity.create(type, id?, slug?, frontmatter, body?)`, resolve the storage path via the registered type's `file_pattern`, write the file atomically (tempfile + rename), invoke `on_create_emit` companions, resolve any pending references whose target id matches the new entity, and emit an audit log entry. When `id` is omitted and the type's `file_pattern` carries a numeric `{id}` or `{n}` placeholder, the system SHALL **auto-mint** the id as `max(existing numeric id for this type across the whole vault) + 1` (vault-global, never per-parent), formatted to the placeholder width, minted inside the single-writer guard so no reservation is required, and SHALL return the minted id in the create result. A slug-only type (no numeric placeholder) still requires a `slug` (or derives it) and is not auto-minted. There is no separate `next_id` verb.

#### Scenario: Project create produces folder + README + timeline

- **GIVEN** `project` type is registered with `file_pattern="Projects/{id}-{slug}/README.md"` and `on_create_emit=["timeline"]`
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

### Requirement: Read returns frontmatter, body, and resolved relations

The system SHALL, on `entity.read(type, id)`, return the entity's frontmatter, body, file path, resolved relations (incoming and outgoing edges from the graph index), and a `version` content-hash token (per the optimistic-concurrency capability) usable as an `if_version` precondition on subsequent writes. Missing entities return a typed `not_found` error.

#### Scenario: Read includes backlinks

- **GIVEN** entity `(type="project", id="136")` exists and entity `(type="adr", id="0001")` has frontmatter `project: 136`
- **WHEN** `entity.read(type="project", id="136")` is called
- **THEN** the response includes a backlinks list containing the ADR

#### Scenario: Read of missing entity returns typed error

- **WHEN** `entity.read(type="project", id="nonexistent")` is called
- **THEN** the call returns an error with reason `not_found`

### Requirement: Update preserves untouched fields

The system SHALL, on `entity.update(type, id, frontmatter?, body?, if_version?, force?)`, merge supplied frontmatter into existing frontmatter (keys not in the call are preserved), replace the body only if `body` is supplied, and emit an audit log entry. Updates run through ValidationService and may produce warnings without blocking. When `if_version` is supplied it is enforced per the optimistic-concurrency capability (retry-then-conflict-file; `force` bypasses); the response includes the new post-write `version`.

#### Scenario: Partial frontmatter update preserves other keys

- **GIVEN** entity has frontmatter `{title: "X", status: "open", owner: "Robin"}`
- **WHEN** `entity.update(type="project", id="136", frontmatter={"status": "closed"})` is called
- **THEN** the file's frontmatter becomes `{title: "X", status: "closed", owner: "Robin"}`

### Requirement: Delete refuses if required-relation incoming

The system SHALL, on `entity.delete(type, id, if_version?, force?)`, check whether other entities reference this entity via `required_relations`. If any do, the call fails with reason `referenced_required` unless the caller passes `force=true`, which proceeds with deletion and surfaces all dangling references as warnings on next `graph.validate_vault`. When `if_version` is supplied it is enforced per the optimistic-concurrency capability before deletion.

#### Scenario: Delete blocked by required relation

- **GIVEN** a project P136 exists
- **AND** an ADR has frontmatter `project: P136` (required relation per ADR schema)
- **WHEN** `entity.delete(type="project", id="P136")` is called without `force`
- **THEN** the call fails with reason `referenced_required` listing the ADR

#### Scenario: Force delete proceeds and dangles refs

- **WHEN** `entity.delete(type="project", id="P136", force=true)` is called in the same setup
- **THEN** the project file is removed
- **AND** the ADR's `project: P136` reference becomes a pending broken_ref

### Requirement: Move re-resolves file pattern atomically

The system SHALL, on `entity.move(type, id, new_parent?, if_version?, force?)`, re-resolve the file_pattern for the entity's **new location** and atomically rename the file (or folder, for folder-rooted entities), emitting one audit entry. Cross-device renames fall back to copy-and-delete with an explicit audit marker. When `if_version` is supplied it is enforced per the optimistic-concurrency capability against the moved entity before the rename. `move` is **id-preserving**: it relocates an entity but does not change its `id`. It has no `new_id` parameter, and because links are id-anchored ([[id-links]]) and the id does not change, `move` rewrites **no** referrers — the previous referrer-frontmatter rewrite is removed. Re-identifying an entity (changing its id) is not a `move`; it is a separate future operation.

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
precondition/version mismatch, or any raised error) SHALL publish nothing. The
event SHALL carry the entity `type`, `id`, resolved `uri`, the mutation `op`
(`created` for create, `updated` for update, `deleted` for delete, `moved` for
move — with the pre-move `old_uri`), the `instance`, and a timestamp. The write
verbs' return contracts are unchanged. (v0.1 emits from create / update / delete /
move; `convert` / `upload` emission is deferred and additive.)

#### Scenario: a successful create publishes a created event

- **WHEN** `create` writes a new entity through the validated path
- **THEN** a `ChangeEvent` with `op = "created"` and the new entity's `type`/`id`/`uri` is published after the write commits

#### Scenario: a successful delete publishes a deleted event

- **WHEN** `delete` removes an entity
- **THEN** a `ChangeEvent` with `op = "deleted"` and that entity's `uri` is published

#### Scenario: a move publishes a moved event with the old uri

- **WHEN** `move` relocates an entity to a new id/parent
- **THEN** a `ChangeEvent` with `op = "moved"`, the new `uri`, and `old_uri` set to the pre-move uri is published

#### Scenario: a rejected write publishes nothing

- **WHEN** a write is refused before it commits (validation error or version mismatch)
- **THEN** no `ChangeEvent` is published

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

The system SHALL stamp lifecycle timestamps on the write path, as ordinary frontmatter, authored only by the system (never required of a hand-authored create). On `entity.create` the system MUST set `updated` to the current time and set `created` to the incoming frontmatter's `created` when present (preserving migration-seeded provenance) or the current time otherwise. On `entity.update` the system MUST set `updated` to the current time and MUST NOT modify `created`. Timestamps use the ISO-8601 UTC form produced by the shared `now_iso()` helper.

#### Scenario: Create stamps both timestamps

- **WHEN** `entity.create(type="note", slug="a", frontmatter={"title": "A"})` is called
- **THEN** the written entity's frontmatter carries a `created` and an `updated` timestamp
- **AND** both are ISO-8601 UTC strings

#### Scenario: Create respects an incoming created (migration provenance)

- **WHEN** `entity.create(type="company", id="085", slug="fabrikam", frontmatter={"title": "Fabrikam", "created": "2026-04-23T00:00:00Z"})` is called
- **THEN** the written `created` is `2026-04-23T00:00:00Z`
- **AND** `updated` is the current time, not the incoming value

#### Scenario: Update bumps updated but preserves created

- **GIVEN** an entity created earlier with `created = 2026-04-23T00:00:00Z`
- **WHEN** `entity.update` changes its body
- **THEN** `created` is still `2026-04-23T00:00:00Z`
- **AND** `updated` is refreshed to the current time

#### Scenario: A no-op skip does not bump updated

- **GIVEN** the migration writer skips an entity whose `source_hash` is unchanged (no `entity.update` is called)
- **THEN** the entity's `updated` timestamp is unchanged

### Requirement: Companion templates render with the container's timestamps

When `entity.create` emits an `on_create_emit` companion (e.g. a project's `timeline`), the system
SHALL make the container's lifecycle timestamps (`created`, `updated`) available to the companion's
template render context, so a template placeholder such as `{{ created }}` resolves to the
container's creation time. The companion is composed at the same instant as its container, so its
`created` equals the container's `created`. This makes the dated timeline seed (per
bootstrap-ontology) land with a real date rather than an unresolved placeholder or empty stub.

#### Scenario: Project create produces a dated timeline

- **GIVEN** `project` type is registered with `on_create_emit=["timeline"]` and the `timeline`
  template seeds `- {{ created }} — Created.`
- **WHEN** `entity.create(type="project", id="137", slug="example", frontmatter={"title": "Example"})`
  is called
- **THEN** `Projects/137-example/timeline.md` exists with a `## Log` entry naming the project's
  `created` date
- **AND** the placeholder is fully resolved (no literal `{{ created }}` remains in the body)

