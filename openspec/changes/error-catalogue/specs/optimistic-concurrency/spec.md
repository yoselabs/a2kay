## ADDED Requirements

### Requirement: A conflict returns the current entity

The system SHALL, when an `if_version` precondition fails, leave the canonical file untouched
and return `version_conflict`, retryable, whose `details` carry `expected` (the caller's
token), `actual` (the file's current token) and `current`: the entity as it is now, in the
same shape a read returns, including its `version`. The caller re-applies its change to
`current` and retries with `current.version`, or gives up. The system SHALL NOT write the
caller's intended content anywhere: no sibling conflict file, no side file of any name.

#### Scenario: A stale update gets back what won

- **GIVEN** an agent read company `acme` at version `abc…`
- **AND** Sam Okoro has since saved a new `status` in Obsidian, so the file is at `def…`
- **WHEN** the agent updates `acme` with `if_version="abc…"`
- **THEN** the call fails with `version_conflict`, `details.expected == "abc…"`, `details.actual == "def…"`
- **AND** `details.current` holds the entity with Sam Okoro's `status` and `version == "def…"`
- **AND** the canonical file keeps Sam Okoro's content
- **AND** no new file appears in the vault

#### Scenario: Retrying with the current version succeeds

- **GIVEN** the conflict above
- **WHEN** the agent re-applies its change and updates with `if_version` set to `details.current.version`
- **THEN** the write succeeds

#### Scenario: force bypasses the precondition

- **GIVEN** a caller that wants last-write-wins despite a stale token
- **WHEN** `entity.update(..., if_version="abc…", force=true)` is called
- **THEN** the precondition is skipped and the write overwrites the canonical file
- **AND** no conflict error is returned

## MODIFIED Requirements

### Requirement: Writes accept an optional if_version precondition

The system SHALL accept an optional `if_version` parameter on `entity.update`, `entity.move`, `entity.delete`, and `entity.convert`. When `if_version` is supplied, the system SHALL recompute the current content hash immediately before writing and proceed only if it matches. When `if_version` is omitted, the write proceeds unconditionally (last-write-wins) — preconditions are opt-in, so existing single-writer flows are unaffected.

#### Scenario: Matching precondition allows the write

- **GIVEN** `entity.read` returned `version="abc…"` for project 136
- **AND** the file has not changed since
- **WHEN** `entity.update(type="project", id="136", frontmatter={"status":"closed"}, if_version="abc…")` is called
- **THEN** the write succeeds
- **AND** the response includes the new post-write `version`

#### Scenario: Stale precondition triggers conflict handling

- **GIVEN** `entity.read` returned `version="abc…"`
- **AND** the file was modified by another writer (Obsidian save) so its current hash is `def…`
- **WHEN** `entity.update(type="project", id="136", body="…", if_version="abc…")` is called
- **THEN** the system returns `version_conflict` carrying the current entity rather than silently overwriting

### Requirement: Non-content writes answer a stale precondition the same way

`entity.delete` and `entity.move` accept `if_version` but change a file's existence or
location rather than its content. The system SHALL, when their precondition fails, return
the same `version_conflict` error as `entity.update` — the same code, the same effect kind
and the same retryable flag — with `details` carrying `expected`, `actual` and `current`.

This is stated because the two verbs once hand-rolled the check and returned an `input`
error instead, so a client matching on the error got a different answer depending on
which verb it had called.

#### Scenario: A stale precondition on delete or move

- **GIVEN** `entity.read` returned `version="abc…"` and another writer has since saved
- **WHEN** `entity.delete(..., if_version="abc…")` or `entity.move(..., if_version="abc…")` is called
- **THEN** the call returns `version_conflict` with `details={expected, actual, current}`
- **AND** the entity is neither deleted nor moved
- **AND** no new file appears in the vault

## REMOVED Requirements

### Requirement: Conflict handling retries then writes a conflict file

**Reason**: The conflict file was written beside the canonical file, where no agent or job
ever read it, and the error named a path the consumer is not meant to see. The loser now
gets the winner back in `details.current` and decides itself (D-C3).

**Migration**: Callers read `details.current` instead of `details.conflict_path` and retry
with `details.current.version`. `details.who` is dropped. Conflict files already in a vault
are ordinary files; the owner reviews and deletes them by hand.
