## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Update preserves untouched fields

The system SHALL, on `entity.update(type, id, version, frontmatter?, body?, force?)`, merge supplied frontmatter into existing frontmatter (keys not in the call are preserved; inline-item lists merge by key), replace the body only if `body` is supplied, and emit an audit log entry. Updates run through ValidationService and may produce warnings without blocking. `version` is enforced per the optimistic-concurrency capability (`force` bypasses); the response includes the new post-write `version`.

#### Scenario: Partial frontmatter update preserves other keys

- **GIVEN** entity has frontmatter `{title: "X", status: "open", owner: "Robin"}`
- **WHEN** `entity.update(type="project", id="136", version=…, frontmatter={"status": "closed"})` is called
- **THEN** the file's frontmatter becomes `{title: "X", status: "closed", owner: "Robin"}`

### Requirement: Delete refuses if required-relation incoming

The system SHALL, on `entity.delete(type, id, version?, force?)`, check whether other entities reference this entity via `required_relations`. If any do, the call fails with reason `referenced_required` unless the caller passes `force=true`, which proceeds with deletion and surfaces all dangling references as warnings on next `graph.validate_vault`. When `version` is supplied it is enforced per the optimistic-concurrency capability before deletion.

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

