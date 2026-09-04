# migration-manifest Specification

## Purpose
A reviewable, git-committable plan for importing an existing corpus: a `manifest.yml` header plus one plain-text entry per source file, each carrying its source path and hash, target kind, frontmatter, clean body, relations, and action. It exists so the judgment calls of a migration are inspected before anything is written to the vault. The manifest is validated before it may be written, and re-prep is a `source_hash` delta rather than a full re-import.

## Requirements
### Requirement: The manifest captures one reviewable entry per source file

The system SHALL define a migration manifest as a directory containing a `manifest.yml`
header (created-at, source-root, ontology pack, entry counts) and one entry file per
source file under `entries/`. Each entry SHALL carry: `source_path` (the stable identity
key), `source_hash` (SHA-256 of the source bytes), `target_kind`, `id` (nullable — writer
mints when null), `frontmatter` (map), `clean_body` (string), `relations` (list), and
`action` (`create` or `skip`). The manifest SHALL be plain text, git-committable, and
human-editable per entry.

#### Scenario: Entry round-trips

- **WHEN** an entry is written and re-read
- **THEN** all fields (`source_path`, `source_hash`, `target_kind`, `id`, `frontmatter`, `clean_body`, `relations`, `action`) are preserved byte-for-byte in their canonical form

#### Scenario: Per-file layout

- **GIVEN** a manifest for three source files
- **THEN** the manifest directory contains `manifest.yml` plus exactly three files under `entries/`
- **AND** editing one entry file leaves the other two unchanged

### Requirement: The manifest is validated before it may be written

The system SHALL provide a validator (`migrate validate --manifest <dir>`) that fails when
an entry is missing a required field, references an unknown `target_kind` for the vault's
installed ontology, has a malformed `source_hash`, or declares a duplicate `source_path`
across entries. A manifest MUST pass validation before the writer will consume it.

#### Scenario: Duplicate source_path rejected

- **GIVEN** two entries with the same `source_path`
- **WHEN** `migrate validate` runs
- **THEN** it fails and names the duplicated `source_path`

#### Scenario: Unknown target_kind rejected

- **GIVEN** an entry with `target_kind: dashboard` on a vault whose ontology has no `dashboard` kind
- **WHEN** `migrate validate` runs
- **THEN** it fails and names the unknown kind

### Requirement: Re-prep is a source_hash delta, not a full re-import

The system SHALL support incremental re-prep: given an existing manifest, only source
files whose current `source_hash` differs from the manifest entry's `source_hash` (or that
have no entry) are candidates for a new AI-prep pass. Unchanged files SHALL NOT be
re-processed.

#### Scenario: Unchanged file is not re-prepped

- **GIVEN** a manifest entry for `X.md` with `source_hash` H
- **WHEN** re-prep runs and `X.md` still hashes to H
- **THEN** `X.md` is reported as unchanged and no new AI pass is invoked for it

#### Scenario: Edited file is flagged for re-prep

- **GIVEN** a manifest entry for `X.md` with `source_hash` H
- **WHEN** `X.md` now hashes to H'
- **THEN** `X.md` is reported as changed and eligible for re-prep

