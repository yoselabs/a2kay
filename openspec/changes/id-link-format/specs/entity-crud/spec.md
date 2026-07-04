## MODIFIED Requirements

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
