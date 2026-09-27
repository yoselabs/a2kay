# attachment-inbox Specification

## Purpose
A drop directory outside the vault is swept on an interval and its settled files are adopted into the vault as quarantined inbox files — guarded, content-hash deduplicated, never auto-linked to an entity. Adoption is deliberately the whole of it: an unlinked inbox file is surfaced for triage so a human or agent decides what it belongs to. The drop directory is configured out-of-band and is optional; without one the capability is inert.

## Requirements

### Requirement: A drop directory is configured out-of-band and is optional

The system SHALL read the drop directory from the `A2KAY_INBOX_DIR` environment variable.
When it is unset, or names a path that does not exist or is not a directory, the adopt
sweep SHALL no-op and report that no inbox is configured, rather than failing. The drop
directory SHALL be outside the vault; whatever syncs into it (Google Drive, iCloud,
Taildrop, Syncthing, downloaded mail attachments) is configuration, not code.

#### Scenario: No inbox configured

- **GIVEN** `A2KAY_INBOX_DIR` is unset
- **WHEN** the adopt sweep runs
- **THEN** it succeeds, adopts nothing, and reports that no inbox is configured

#### Scenario: Configured path is missing

- **GIVEN** `A2KAY_INBOX_DIR` names a path that does not exist
- **WHEN** the adopt sweep runs
- **THEN** it succeeds and adopts nothing

### Requirement: The adopt sweep runs on an interval as a scheduled job

The system SHALL run the drop-directory adopt sweep as a scheduled job on an interval
schedule with no change-event triggers, because the change bus carries only vault entity
events and a directory outside the vault has no event source. The job SHALL be inert until
the vault is trusted and SHALL NOT run when the internal spoke is unavailable.

#### Scenario: The sweep runs without a triggering entity event

- **WHEN** the job scheduler's backstop tick finds the adopt-sweep due
- **THEN** the sweep runs with no `node_uri` argument and processes the whole drop directory

#### Scenario: An untrusted vault does not adopt

- **GIVEN** a vault that has not been trusted
- **WHEN** the scheduler ticks
- **THEN** the adopt sweep does not run and no file is adopted

### Requirement: Only settled, non-placeholder files are considered

The system SHALL skip, without error, any entry in the drop directory that is a dotfile,
starts with `~$`, or carries a partial-transfer suffix (`.part`, `.tmp`, `.crdownload`,
`.download`, `.icloud`). The system SHALL further skip any file whose modification time is
more recent than the settle interval, so that a file still being written or synced is not
adopted mid-transfer.

#### Scenario: A partial download is skipped

- **GIVEN** the drop directory contains `report.pdf.part`
- **WHEN** the sweep runs
- **THEN** nothing is adopted for it and the sweep reports no error

#### Scenario: An iCloud placeholder is skipped

- **GIVEN** the drop directory contains a `.icloud` placeholder stub
- **WHEN** the sweep runs
- **THEN** the stub is skipped rather than adopted as a file

#### Scenario: A file that arrived seconds ago waits for the next sweep

- **GIVEN** a file whose mtime is more recent than the settle interval
- **WHEN** the sweep runs
- **THEN** it is skipped
- **AND** on a later sweep, once settled, it is adopted

### Requirement: Adopted files are guarded and content-hash deduplicated

The system SHALL, for each settled candidate, assert `is_file()`, reject a file whose
`stat()` size exceeds the attachment store cap, and reject a media type outside the
attachment allowlist — re-imposing the same guards the direct ingress applies, because the
drop directory is an untrusted ingress. The system SHALL compute the SHA-256 of the file's
content and SHALL NOT adopt a file whose hash matches an already-adopted inbox file, so
that sync conflict copies and repeated sweeps do not produce duplicates.

The system SHALL NOT delete or move the source file out of the drop directory. The drop
directory is synced, so removing a file there propagates the deletion to the user's other
devices; idempotence comes from the content hash, not from consuming the file.

#### Scenario: The same file is not adopted twice across sweeps

- **GIVEN** a file that a previous sweep already adopted
- **WHEN** the sweep runs again with the file still in place
- **THEN** no second inbox file is created
- **AND** the source file is still present in the drop directory

#### Scenario: A sync conflict copy is deduplicated by content

- **GIVEN** the drop directory contains `report.pdf` and a byte-identical `report (1).pdf`
- **WHEN** the sweep runs
- **THEN** exactly one inbox file is created

#### Scenario: An oversized or disallowed file is skipped, not adopted

- **WHEN** a candidate exceeds the store cap or resolves to a media type outside the allowlist
- **THEN** it is skipped and reported
- **AND** no inbox file entity is created for it

### Requirement: An adopted file becomes a quarantined inbox file, never an auto-link

The system SHALL create, for each adopted file, an `inbox_file` entity carrying the file's
bytes as its attachment, with `status: unlinked` and recording the content hash, the origin
path, and the adoption time. The system SHALL NOT attach an adopted file to any pre-existing
entity and SHALL NOT infer which entity it belongs to — auto-linking is both a security hole
and a wrong-link hazard, so classification stays conversational. The system SHALL emit an
audit entry for each adoption.

#### Scenario: Adoption creates a quarantined entity

- **GIVEN** a settled, allowed file in the drop directory
- **WHEN** the sweep runs
- **THEN** an `inbox_file` entity is created with `status: unlinked`
- **AND** the file's bytes are stored as that entity's attachment
- **AND** no other entity in the vault is modified

#### Scenario: Adoption is audited

- **WHEN** a file is adopted
- **THEN** an audit entry records the adoption

### Requirement: Unlinked inbox files are surfaced for triage

The system SHALL surface unlinked inbox files on two agent-facing paths, so the drop
directory cannot silently rot into a second forgotten inbox:

- `meta.intro` SHALL offer an `inbox` section listing the unlinked inbox files, so a new
  session can proactively ask the user to classify what arrived. Each listed file SHALL
  carry the `origin_path` it was adopted from, so the section is a receipt the owner can
  cross-reference against the drop folder to know what has been captured and is safe to
  delete. When an adopted file recorded no origin (older adoptions), `origin_path` SHALL
  be null rather than an error.
- `graph.validate_vault` SHALL report one finding per unlinked inbox file, so the condition
  is checkable rather than merely prompted.

#### Scenario: intro surfaces newly arrived files

- **GIVEN** three adopted inbox files with `status: unlinked`
- **WHEN** `meta.intro` is called requesting the `inbox` section
- **THEN** the response lists all three with their names and media types

#### Scenario: intro pairs each file with the path it was adopted from

- **GIVEN** an adopted inbox file recording an `origin_path`
- **WHEN** `meta.intro` is called requesting the `inbox` section
- **THEN** the listed file carries that `origin_path`

#### Scenario: validate_vault reports unlinked inbox files

- **GIVEN** an inbox file with `status: unlinked`
- **WHEN** `graph.validate_vault` runs
- **THEN** the report contains a finding for it
- **AND** the report's summary counts that finding

#### Scenario: A triaged file stops nagging

- **GIVEN** an inbox file whose `status` is no longer `unlinked`
- **WHEN** `meta.intro` and `graph.validate_vault` run
- **THEN** neither surfaces it

### Requirement: A dropped file is quarantined as a dropped_file

A file adopted from the drop folder SHALL become a `dropped_file` entity (`status: unlinked`)
placed by that kind's `file_pattern` (`Drops/{slug}.md` in the kernel pack). The surfaces
that report unlinked drops SHALL read the folder from the kind's pattern and SHALL report
nothing when `dropped_file` is not registered.

#### Scenario: Adoption lands where the kind says

- **GIVEN** the kernel pack and a settled `report.pdf` in the drop folder
- **WHEN** the adopt sweep runs
- **THEN** `Drops/report.md` exists as a `dropped_file` with `status: unlinked`, carrying `report.pdf`

#### Scenario: No kind, no nag

- **GIVEN** a vault whose ontology has no `dropped_file`
- **WHEN** `intro` runs and the vault is validated
- **THEN** neither reports unlinked drops
