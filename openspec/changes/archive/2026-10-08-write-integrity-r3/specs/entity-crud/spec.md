## MODIFIED Requirements

### Requirement: Delete refuses if required-relation incoming

The system SHALL, on `delete(ref, version?, force?)`, refuse while the entity contains children
(entities whose parent it is): the call fails `referenced_required` with `details.reason`
`has_children` and `details.children` listing them as refs, **with or without `force`** — children
are moved or deleted first, never orphaned. A link to the entity, in any other entity's body (`[[…]]`)
or link field, SHALL refuse the delete the same way, `details.links` listing each as `{ref, text}`,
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
- **THEN** the call fails `referenced_required` with `details.links == [{"ref": "project/2", "text": "Alpha"}]`

#### Scenario: Force delete reports the entities whose links it left

- **WHEN** `delete(ref="project/1", force=true)` is called in the same setup
- **THEN** the project is removed, `project/2`'s body reads `See Alpha`, no broken ref is left, and `dangling_referrers` lists `project/2`

#### Scenario: A forced delete leaves no name to bind to a namesake

- **GIVEN** a claim whose `evidence` links a signal titled "Vendor blog post"
- **WHEN** the signal is deleted with `force`, then a new signal with the same title is created
- **THEN** the claim's `evidence` no longer holds the link, and the new signal has no backlink from the claim

## ADDED Requirements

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
