# migration-writer Specification

## Purpose
Applies a validated migration manifest to the vault: upsert keyed by `source_path`, entries whose content hash is unchanged skipped, relations resolved only after every node exists. It is resumable after a partial failure and has a dry run that reports the plan without writing, so a high-volume import can be attempted, interrupted, and continued without duplicating or corrupting what already landed.

## Requirements
### Requirement: The writer upserts each entry keyed by source_path

The system SHALL, for each manifest entry, look up any existing vault entity whose
frontmatter `source_path` equals the entry's `source_path`. If found, the writer SHALL
update that entity in place; if not found, it SHALL create a new entity. Every written
entity SHALL carry `source_path` and `source_hash` in its frontmatter (provenance). A
second run of the same manifest SHALL create zero new entities.

#### Scenario: Second write of the same manifest creates no dupes

- **GIVEN** a manifest written once into a vault
- **WHEN** the writer runs the same manifest again
- **THEN** the entity count is unchanged
- **AND** every entry resolves to update-or-skip, never create

#### Scenario: Provenance is stamped on every entity

- **WHEN** an entry is written
- **THEN** the resulting entity's frontmatter contains its `source_path` and `source_hash`

### Requirement: Unchanged entries are skipped by content hash

The system SHALL skip writing an entry whose `source_hash` equals the `source_hash`
already stored on the resolved target entity — no write, no reindex, no change event. Only
entries new or hash-drifted are written.

#### Scenario: All-skip on a no-op re-run

- **GIVEN** a manifest fully written into a vault
- **WHEN** the writer runs again with no manifest changes
- **THEN** every entry is reported as `skip`
- **AND** no `ChangeEvent` is published and the vault git status is clean

### Requirement: The writer is resumable after partial failure

The system SHALL write entries independently so that a failure on one entry leaves prior
entries committed and does not corrupt the manifest. Re-running SHALL skip already-written
entries and retry the failed one.

#### Scenario: Resume after mid-run failure

- **GIVEN** a 3-entry manifest where entry 2 fails on the first run (1 committed)
- **WHEN** the writer runs again
- **THEN** entry 1 is skipped, entry 2 is retried, entry 3 is written
- **AND** the final entity count is 3 with no dupes

### Requirement: Dry-run reports the plan without writing

The system SHALL provide `migrate write --dry-run` that computes, per entry,
`create` | `update` | `skip` against the current vault and reports counts and a per-entry
plan, writing nothing.

#### Scenario: Dry-run after a real run is all-skip

- **GIVEN** a manifest fully written into a vault
- **WHEN** `migrate write --dry-run` runs
- **THEN** it reports every entry as `skip` and makes no vault changes

#### Scenario: Dry-run on a fresh vault plans all creates

- **GIVEN** an empty vault and an N-entry manifest
- **WHEN** `migrate write --dry-run` runs
- **THEN** it reports N `create` and 0 `update`/`skip`, writing nothing

### Requirement: Relations resolve after all nodes exist

The system SHALL wire entry `relations` in a second pass, after all entities in the
manifest have been created, so that forward references between migrated entities resolve.

#### Scenario: Forward reference resolves

- **GIVEN** entry A declares a relation to entry B, and B appears later in the manifest
- **WHEN** the writer runs
- **THEN** both entities are created and the A→B relation is present after the run

