# optimistic-concurrency Specification

## Purpose
Concurrent writes to the same entity from different sessions, resolved without locks. A read returns a content-hash version token and a write carries it back as `version`; a stale one is refused with `version_conflict`, whose details hand back the entity as it is now — so a losing write is never silently dropped, never blocks the winner, and leaves no file behind: the caller re-applies its change to what won and retries.

## Requirements

### Requirement: Read returns a content-hash version token

The system SHALL, on `entity.read(type, id)`, include a `version` field in the response equal to the SHA-256 content hash of the entity's canonicalized on-disk representation. The canonical form is: frontmatter keys sorted lexicographically, LF line endings, exactly one trailing newline, computed over `frontmatter + body`. The same canonicalization SHALL be used everywhere a version is computed, so a token taken from a read can be compared byte-for-byte against the file's current state.

#### Scenario: Read exposes version token

- **GIVEN** entity `(type="project", id="136")` exists on disk
- **WHEN** `entity.read(type="project", id="136")` is called
- **THEN** the response includes a `version` field that is a 64-character lowercase hex SHA-256 digest
- **AND** calling read again without any change returns the identical `version`

### Requirement: Non-content writes answer a stale precondition the same way

`entity.delete` and `entity.move` accept an optional `version` but change a file's existence or
location rather than its content, so there is no intended document to merge. The system SHALL,
when their precondition fails, return the same `version_conflict` error as `entity.update` —
the same code, the same effect kind and the same retryable flag — with `details` carrying
`expected`, `actual` and `current`. The system SHALL NOT retry: there is no fresher base to
re-merge against.

This is stated because the two verbs once hand-rolled the check and returned an `input`
error instead, so a client matching on the error got a different answer depending on
which verb it had called.

#### Scenario: A stale precondition on delete or move

- **GIVEN** `entity.read` returned `version="abc…"` and another writer has since saved
- **WHEN** `entity.delete(..., version="abc…")` or `entity.move(..., version="abc…")` is called
- **THEN** the call returns `version_conflict` with `details={expected, actual, current}`
- **AND** the entity is neither deleted nor moved
- **AND** no new file appears in the vault

### Requirement: An update carries the version it read

`entity.update` SHALL require `version`, the token `entity.read` returned. The system SHALL
recompute the current content hash immediately before writing and proceed only if it matches.
When it differs, the system SHALL leave the canonical file untouched and refuse the write with
`version_conflict`, retryable, whose `details` carry `expected` (the caller's token), `actual`
(the file's current token) and `current`: the entity as it is now, in the same shape a read
returns, including its `version`. The caller re-applies its change to `current` and retries
with `current.version`, or gives up. `force=true` skips the comparison. The system SHALL NOT
write the caller's intended content anywhere: no sibling conflict file, no side file of any
name.

#### Scenario: A stale update is refused with the current content

- **GIVEN** an agent read company `acme` at version `abc…`
- **AND** Sam Okoro has since saved a new `status` in Obsidian, so the file is at `def…`
- **WHEN** the agent updates `acme` with `version="abc…"`
- **THEN** the call fails with `version_conflict`, `details.expected == "abc…"`, `details.actual == "def…"`
- **AND** `details.current` holds the entity with Sam Okoro's `status` and `version == "def…"`
- **AND** the canonical file keeps Sam Okoro's content
- **AND** no new file appears in the vault

#### Scenario: Retrying with the current version succeeds

- **GIVEN** the conflict above
- **WHEN** the agent re-applies its change and updates with `version` set to `details.current.version`
- **THEN** the write succeeds

#### Scenario: An update without a version is refused

- **WHEN** `entity.update` is called without `version`
- **THEN** it fails `invalid_argument` naming `version`

#### Scenario: force skips the comparison

- **WHEN** `entity.update(..., version="a1b2", force=true)` is called with a stale version
- **THEN** the write proceeds
- **AND** no conflict error is returned
