# optimistic-concurrency Specification

## Purpose
Concurrent writes to the same entity from different sessions, resolved without locks. A read returns a content-hash version token, a write may carry it as an `if_version` precondition, and a conflict retries before falling back to writing a conflict file — so a losing write is never silently dropped and never blocks the winner.

## Requirements
### Requirement: Read returns a content-hash version token

The system SHALL, on `entity.read(type, id)`, include a `version` field in the response equal to the SHA-256 content hash of the entity's canonicalized on-disk representation. The canonical form is: frontmatter keys sorted lexicographically, LF line endings, exactly one trailing newline, computed over `frontmatter + body`. The same canonicalization SHALL be used everywhere a version is computed, so a token taken from a read can be compared byte-for-byte against the file's current state.

#### Scenario: Read exposes version token

- **GIVEN** entity `(type="project", id="136")` exists on disk
- **WHEN** `entity.read(type="project", id="136")` is called
- **THEN** the response includes a `version` field that is a 64-character lowercase hex SHA-256 digest
- **AND** calling read again without any change returns the identical `version`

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
- **THEN** the system enters conflict handling (retry-then-conflict-file) rather than silently overwriting

### Requirement: Conflict handling retries then writes a conflict file

The system SHALL, when an `if_version` precondition fails, re-read the current entity and retry the merge up to 2 times (re-resolving the version each attempt). If the precondition still fails after retries, the system SHALL NOT overwrite the canonical file; instead it SHALL write the caller's intended content to a sibling conflict file named `<base>.conflict.<iso8601-utc>.<who>.md` and return a `version_conflict` typed error whose details carry the conflict-file path, the expected and actual versions, and the principal. The canonical file is never lost.

#### Scenario: Persistent conflict produces a conflict file, not an overwrite

- **GIVEN** an `if_version` precondition that keeps failing (a fast concurrent writer)
- **WHEN** `entity.update(..., if_version="abc…")` exhausts its 2 retries
- **THEN** the canonical file retains the other writer's content
- **AND** a file `…/README.conflict.2026-05-29T14-03-22Z.kay-demo.md` is written with the caller's intended content
- **AND** the call returns `version_conflict` with `details={conflict_path, expected, actual, who}`

#### Scenario: force bypasses the precondition

- **GIVEN** a caller that wants last-write-wins despite a stale token
- **WHEN** `entity.update(..., if_version="abc…", force=true)` is called
- **THEN** the precondition is skipped and the write overwrites the canonical file
- **AND** no conflict file is created


### Requirement: Non-content writes answer a stale precondition the same way

`entity.delete` and `entity.move` accept `if_version` but change a file's existence or
location rather than its content, so there is no intended document to merge and nothing
to park beside the canonical file. The system SHALL, when their precondition fails,
return the same `version_conflict` typed error as `entity.update` — the same error kind
and the same retryable flag — with `details` carrying the expected and actual versions
and no `conflict_path`. The system SHALL NOT retry: there is no fresher base to re-merge
against.

This is stated because the two verbs once hand-rolled the check and returned an `input`
error instead, so a client matching on the error type got a different answer depending on
which verb it had called.

#### Scenario: A stale precondition on delete or move

- **GIVEN** `entity.read` returned `version="abc…"` and another writer has since saved
- **WHEN** `entity.delete(..., if_version="abc…")` or `entity.move(..., if_version="abc…")` is called
- **THEN** the call returns `version_conflict` with `details={expected, actual}`
- **AND** the entity is neither deleted nor moved
- **AND** no conflict file is created
