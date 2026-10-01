## ADDED Requirements

### Requirement: An update carries the version it read

`entity.update` SHALL require `version`, the token `entity.read` returned. The system SHALL
recompute the current content hash immediately before writing and proceed only if it matches.
When it differs, the system SHALL refuse the write with a `version_conflict` typed error whose
`details` carry the expected and actual versions and the current entity (`frontmatter`, `body`,
`version`), so the caller redoes its edit without another read. `force=true` skips the comparison.
No conflict file is written.

#### Scenario: A stale update is refused with the current content

- **GIVEN** an agent read note/n1 at version `a1b2`, and the entity has since changed
- **WHEN** it calls `entity.update(type="note", id="n1", body="…", version="a1b2")`
- **THEN** the write is refused with `version_conflict`
- **AND** `details.current` carries the current frontmatter, body and version
- **AND** no conflict file is created and the canonical file is unchanged

#### Scenario: An update without a version is refused

- **WHEN** `entity.update` is called without `version`
- **THEN** it fails with an input error naming `version`

#### Scenario: force skips the comparison

- **WHEN** `entity.update(..., version="a1b2", force=true)` is called with a stale version
- **THEN** the write proceeds

## MODIFIED Requirements

### Requirement: Non-content writes answer a stale precondition the same way

`entity.delete` and `entity.move` accept an optional `version` but change a file's existence or
location rather than its content, so there is no intended document to merge. The system SHALL,
when their precondition fails, return the same `version_conflict` typed error as `entity.update` —
the same error kind and the same retryable flag — with `details` carrying the expected and actual
versions. The system SHALL NOT retry: there is no fresher base to re-merge against.

This is stated because the two verbs once hand-rolled the check and returned an `input`
error instead, so a client matching on the error type got a different answer depending on
which verb it had called.

#### Scenario: A stale precondition on delete or move

- **GIVEN** `entity.read` returned `version="abc…"` and another writer has since saved
- **WHEN** `entity.delete(..., version="abc…")` or `entity.move(..., version="abc…")` is called
- **THEN** the call returns `version_conflict` with `details={expected, actual}`
- **AND** the entity is neither deleted nor moved
- **AND** no conflict file is created

## REMOVED Requirements

### Requirement: Writes accept an optional if_version precondition

**Reason**: an optional precondition is skipped whenever an agent forgets it; the version is now
required on update and named `version` on every write verb.
**Migration**: pass the `version` from `entity.read` as `version`.

### Requirement: Conflict handling retries then writes a conflict file

**Reason**: with the version required, every stale agent write would leave a conflict file in the
vault. The refusal now carries the current entity instead, which is what the caller needs to redo
the edit.
**Migration**: on `version_conflict`, rebuild the edit from `details.current` and retry.
