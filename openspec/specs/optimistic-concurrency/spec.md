# optimistic-concurrency Specification

## Purpose
Concurrent writes to the same entity from different sessions, resolved without locks. A read returns a content-hash version token and a write carries it back as `version`; a stale one is refused with `version_conflict`, whose details hand back the entity as it is now — so a losing write is never silently dropped, never blocks the winner, and leaves no file behind: the caller re-applies its change to what won and retries.

## Requirements

### Requirement: Read returns a content-hash version token

The system SHALL, on `read(ref)`, include `meta.version` in the response, equal to the SHA-256
content hash of the entity's canonicalized stored representation. The canonical form is:
frontmatter keys sorted lexicographically, LF line endings, exactly one trailing newline,
computed over `frontmatter + body`. The same canonicalization SHALL be used everywhere a version
is computed, so a token taken from a read can be compared byte-for-byte against the entity's
current state.

#### Scenario: Read exposes version token

- **GIVEN** entity `project/136` exists
- **WHEN** `read(ref="project/136")` is called
- **THEN** the response's `meta.version` is a 64-character lowercase hex SHA-256 digest
- **AND** calling read again without any change returns the identical `meta.version`

### Requirement: Non-content writes answer a stale precondition the same way

`delete` accepts an optional `version`, and an `update` whose only change is `parent` changes
where an entity sits rather than its content. The system SHALL, when either's precondition
fails, return the same `version_conflict` error as a content `update` — the same code, the same
effect kind and the same retryable flag — with `details` carrying `expected`, `actual` and
`current` (the entity as `read` returns it). The system SHALL NOT retry: there is no fresher
base to re-merge against.

This is stated because delete and the old `move` once hand-rolled the check and returned an
`input` error instead, so a client matching on the error got a different answer depending on
which verb it had called.

#### Scenario: A stale precondition on delete or move

- **GIVEN** `read` returned `meta.version="abc…"` and another writer has since saved
- **WHEN** `delete(ref=…, version="abc…")` or `update(ref=…, version="abc…", parent=…)` is called
- **THEN** the call returns `version_conflict` with `details={expected, actual, current}`
- **AND** the entity is neither deleted nor moved
- **AND** no new file appears in the vault

### Requirement: An update carries the version it read

`update` SHALL require `version`, the `meta.version` a `read` returned. The system SHALL
recompute the current content hash immediately before writing and proceed only if it matches.
When it differs, the system SHALL refuse the write with `version_conflict` whose `details` carry
`expected`, `actual` and `current`, the entity as `read` returns it (`fields`, `body`, `meta`
with its `version`), so the caller redoes its edit without another read. `force=true` skips the
comparison. No conflict file is written.

#### Scenario: A stale update is refused with the current content

- **GIVEN** an agent read `note/n1` at version `a1b2`, and the entity has since changed
- **WHEN** it calls `update(ref="note/n1", body="…", version="a1b2")`
- **THEN** the write is refused with `version_conflict`
- **AND** `details.current` carries the current fields, body and `meta.version`
- **AND** no conflict file is created and the stored entity is unchanged

#### Scenario: A stale update is a conflict before its values are checked

- **GIVEN** an agent read `note/n1` at version `a1b2`, and the entity has since changed
- **WHEN** it calls `update(ref="note/n1", version="a1b2", fields=…)` with a value that would be refused on its own (a set sent in `fields`, a link naming nothing)
- **THEN** the write is refused with `version_conflict` carrying `details.current`
- **AND** only a refusal that needs no entity (an argument's shape: `edits` with `body`, a server-owned key, `add` on a field that is not a set, a title over two lines) comes before it

#### Scenario: Retrying with the current version succeeds

- **GIVEN** the conflict above
- **WHEN** the agent re-applies its change and updates with `version` set to `details.current.version`
- **THEN** the write succeeds

#### Scenario: An update without a version is refused

- **WHEN** `update` is called without `version`
- **THEN** it fails `invalid_argument` naming `version`

#### Scenario: force skips the comparison

- **WHEN** `update(..., version="a1b2", force=true)` is called with a stale version
- **THEN** the write proceeds
