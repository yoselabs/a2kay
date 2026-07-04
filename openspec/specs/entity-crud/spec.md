# entity-crud Specification

## Purpose
TBD - created by archiving change a2kay-foundation. Update Purpose after archive.
## Requirements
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

### Requirement: Read returns frontmatter, body, and resolved relations

The system SHALL, on `entity.read(kind, id)`, return the entity's frontmatter, body, file path, resolved relations (incoming and outgoing edges from the graph index), and a `version` content-hash token (per the optimistic-concurrency capability) usable as an `if_version` precondition on subsequent writes. Missing entities return a typed `not_found` error.

#### Scenario: Read includes backlinks

- **GIVEN** entity `(kind="project", id="136")` exists and entity `(kind="adr", id="0001")` has frontmatter `project: 136`
- **WHEN** `entity.read(kind="project", id="136")` is called
- **THEN** the response includes a backlinks list containing the ADR

#### Scenario: Read of missing entity returns typed error

- **WHEN** `entity.read(kind="project", id="nonexistent")` is called
- **THEN** the call returns an error with reason `not_found`

### Requirement: Update preserves untouched fields

The system SHALL, on `entity.update(kind, id, frontmatter?, body?, if_version?, force?)`, merge supplied frontmatter into existing frontmatter (keys not in the call are preserved), replace the body only if `body` is supplied, and emit an audit log entry. Updates run through ValidationService and may produce warnings without blocking. When `if_version` is supplied it is enforced per the optimistic-concurrency capability (retry-then-conflict-file; `force` bypasses); the response includes the new post-write `version`.

#### Scenario: Partial frontmatter update preserves other keys

- **GIVEN** entity has frontmatter `{title: "X", status: "open", owner: "Robin"}`
- **WHEN** `entity.update(kind="project", id="136", frontmatter={"status": "closed"})` is called
- **THEN** the file's frontmatter becomes `{title: "X", status: "closed", owner: "Robin"}`

### Requirement: Delete refuses if required-relation incoming

The system SHALL, on `entity.delete(kind, id, if_version?, force?)`, check whether other entities reference this entity via `required_relations`. If any do, the call fails with reason `referenced_required` unless the caller passes `force=true`, which proceeds with deletion and surfaces all dangling references as warnings on next `graph.validate_vault`. When `if_version` is supplied it is enforced per the optimistic-concurrency capability before deletion.

#### Scenario: Delete blocked by required relation

- **GIVEN** a project P136 exists
- **AND** an ADR has frontmatter `project: P136` (required relation per ADR schema)
- **WHEN** `entity.delete(kind="project", id="P136")` is called without `force`
- **THEN** the call fails with reason `referenced_required` listing the ADR

#### Scenario: Force delete proceeds and dangles refs

- **WHEN** `entity.delete(kind="project", id="P136", force=true)` is called in the same setup
- **THEN** the project file is removed
- **AND** the ADR's `project: P136` reference becomes a pending broken_ref

### Requirement: Move re-resolves file pattern atomically

The system SHALL, on `entity.move(kind, id, new_parent?, if_version?, force?)`, re-resolve the file_pattern for the entity's **new location** and atomically rename the file (or folder, for folder-rooted entities), emitting one audit entry. Cross-device renames fall back to copy-and-delete with an explicit audit marker. When `if_version` is supplied it is enforced per the optimistic-concurrency capability against the moved entity before the rename. `move` is **id-preserving**: it relocates an entity but does not change its `id`. It has no `new_id` parameter, and because links are id-anchored ([[id-links]]) and the id does not change, `move` rewrites **no** referrers — the previous referrer-frontmatter rewrite is removed. Re-identifying an entity (changing its id) is not a `move`; it is a separate future operation.

#### Scenario: Relocate under a new parent preserves id and links

- **GIVEN** an entity whose file_pattern is parent-rooted and 3 nodes link to it via `[[kind/id]]`
- **WHEN** `entity.move(kind=…, id=…, new_parent=…)` is called
- **THEN** the entity's file moves under the new parent's path
- **AND** its `id` is unchanged and all 3 inbound links still resolve (no referrer rewrites)
- **AND** the audit log records one move entry

#### Scenario: Move does not accept an id change

- **WHEN** a caller attempts to change an entity's id via `move`
- **THEN** there is no `new_id` parameter to do so (the entity's id is immutable under move)

### Requirement: List paginated via Page

The system SHALL, on `entity.list(kind, filter?, limit?, cursor?)`, return a `Page[Entity]` with `items` (up to `limit`), `next_cursor` (or null), and `total_count` when cheap to compute.

#### Scenario: List with cursor pagination

- **GIVEN** 50 projects exist
- **WHEN** `entity.list(kind="project", limit=20)` is called
- **THEN** the response has 20 items and a non-null `next_cursor`

### Requirement: Convert preserves identity across kind change

The system SHALL, on `entity.convert(kind, id, new_kind)`, move the entity to the new kind's `file_pattern`, validate frontmatter against the new schema (warn-class), preserve the entity id, and emit an audit entry. Conversions are only allowed for `(kind, new_kind)` pairs declared in the source kind's `allowed_conversions` list (in the schema). When the conversion crosses shape from `container` to `leaf`, the system SHALL first synchronously reindex and verify the source has **zero children** in the graph; if any child exists the conversion MUST fail with reason `downgrade_not_childless` (listing the blocking child ids) and MUST NOT relocate the file. This childless guard has no `force` bypass. Because identity is the path id (folder-primary, ADR 0032) and links are id-anchored, a preserved id means no inbound link is rewritten.

#### Scenario: Promote raw_signal to scoping_doc

- **GIVEN** raw_signal kind declares `allowed_conversions=["scoping_doc"]`
- **AND** entity `(kind="raw_signal", id="r1")` exists
- **WHEN** `entity.convert(kind="raw_signal", id="r1", new_kind="scoping_doc")` is called
- **THEN** the file moves to the scoping_doc file_pattern
- **AND** the file's frontmatter `kind` field becomes `scoping_doc`

#### Scenario: Disallowed conversion rejected

- **GIVEN** raw_signal kind declares `allowed_conversions=["scoping_doc"]` (does not include `project`)
- **WHEN** `entity.convert(kind="raw_signal", id="r1", new_kind="project")` is called
- **THEN** the call fails with reason `conversion_not_allowed`

#### Scenario: Container-to-leaf downgrade blocked while children exist

- **GIVEN** a container kind entity that has at least one child in the graph
- **AND** the source kind declares an `allowed_conversions` entry to a `leaf` kind
- **WHEN** `entity.convert` to that leaf kind is called
- **THEN** the call fails with reason `downgrade_not_childless`
- **AND** the source file is not relocated

#### Scenario: Container-to-leaf downgrade allowed when childless

- **GIVEN** a container kind entity with no children in the graph
- **AND** the source kind declares an `allowed_conversions` entry to a `leaf` kind
- **WHEN** `entity.convert` to that leaf kind is called
- **THEN** the entity relocates to the leaf `file_pattern` with its id preserved

### Requirement: Upload attachment creates stub plus binary

The system SHALL, on `entity.upload(parent_kind, parent_id, attachment_role, file? , path?)`, accept the binary in exactly one of two mutually exclusive modes — inline `file` bytes or a local `path` the server reads directly (per the surface-reconciler capability) — write the binary to `raw/` (when `attachment_role="source"`) or `artifacts/` (when `attachment_role="export"`), run conversion, and create the paired `.md` stub at the corresponding `raw-md/` or `artifacts-md/` location with frontmatter including `attachment`, `attachment_role`, and the `conversion` block.

#### Scenario: Upload xlsx as source

- **WHEN** `entity.upload(parent_kind="project", parent_id="136", file=<bytes>, filename="estimate.xlsx", attachment_role="source")` is called
- **THEN** `Projects/136-…/raw/estimate.xlsx` contains the binary
- **AND** `Projects/136-…/raw-md/estimate.md` exists with frontmatter `attachment: ../raw/estimate.xlsx`, `attachment_role: source`, `kind: raw_signal`
- **AND** the conversion job is enqueued

#### Scenario: Upload pptx as export

- **WHEN** `entity.upload(parent_kind="project", parent_id="136", file=<bytes>, filename="deck.pptx", attachment_role="export")` is called
- **THEN** `Projects/136-…/artifacts/deck.pptx` contains the binary
- **AND** `Projects/136-…/artifacts-md/deck.md` is created with `attachment_role: export, kind: artifact`

### Requirement: Download returns binary

The system SHALL, on `entity.download(kind, id, name=None, format="bytes")`, return the bytes of a raw attachment of the entity: the attachment named `name`, or the sole attachment when `name` is omitted (failing `ambiguous_attachment` when several exist). The resolved attachment path MUST be inside the vault root; a reference that escapes the vault (containing `..` or absolute) SHALL be refused with `attachment_out_of_bounds` rather than read. An entity with no matching attachment returns `no_attachment`. `format="bytes"` returns the bytes; `format="link"` is reserved and returns `not_implemented`.

#### Scenario: Download returns the source binary

- **GIVEN** entity `(kind="raw_signal", id="r1")` has an attachment `estimate.xlsx`
- **WHEN** `entity.download(kind="raw_signal", id="r1", name="estimate.xlsx")` is called
- **THEN** the response contains the xlsx bytes

#### Scenario: An out-of-vault attachment reference is refused

- **GIVEN** an entity whose attachment reference resolves outside the vault (e.g. `../../../../etc/passwd`)
- **WHEN** `entity.download` is called for it
- **THEN** it fails with `attachment_out_of_bounds` and no bytes are read

### Requirement: Committed entity writes publish a ChangeEvent

A committed entity write SHALL publish exactly one `ChangeEvent` to the in-process
change bus, **after** the write is durable (file written, graph re-indexed, search
updated) and **only** on success. A write that is rejected (validation failure,
precondition/version mismatch, or any raised error) SHALL publish nothing. The
event SHALL carry the entity `kind`, `id`, resolved `uri`, the mutation `op`
(`created` for create, `updated` for update, `deleted` for delete, `moved` for
move — with the pre-move `old_uri`), the `instance`, and a timestamp. The write
verbs' return contracts are unchanged. (v0.1 emits from create / update / delete /
move; `convert` / `upload` emission is deferred and additive.)

#### Scenario: a successful create publishes a created event

- **WHEN** `create` writes a new entity through the validated path
- **THEN** a `ChangeEvent` with `op = "created"` and the new entity's `kind`/`id`/`uri` is published after the write commits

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

### Requirement: List summary title resolves through the kind's label field

The `list_` verb's `EntitySummary.title` SHALL be resolved through the kind's label field and its declared aliases, consistent with graph indexing, so listings of a foreign-vocabulary vault show titles rather than nulls.

#### Scenario: Aliased label appears in the summary

- **GIVEN** a kind whose label field declares `aliases: [name]`
- **WHEN** `list_` returns a summary for an entity carrying `name:` (and no canonical key)
- **THEN** the summary's title is the value of `name:`

#### Scenario: Missing under all keys yields a null title

- **GIVEN** a kind whose label field declares `aliases: [name]`
- **WHEN** `list_` returns a summary for an entity carrying neither the canonical key nor `name:`
- **THEN** the summary's title is null

