## ADDED Requirements

### Requirement: Projection reads only source bytes that match the manifest

The system SHALL, before converting a source attachment whose manifest entry records a
`sha256`, check the bytes against it. On a mismatch — including an LFS pointer file standing
in for bytes that were never fetched — the projection SHALL set `projection_status: failed`
with reason `attachment_unverified` and SHALL NOT write the managed region. An entry without a
`sha256` SHALL be projected as before.

#### Scenario: A pointer file is not projected

- **GIVEN** an `artifact` entity marked `pending` whose source file on disk is an LFS pointer
- **WHEN** the projection job runs
- **THEN** `projection_status` becomes `failed` with reason `attachment_unverified`
- **AND** the body's managed region is unchanged

#### Scenario: Matching bytes are projected

- **GIVEN** a pending `artifact` whose source bytes match the recorded `sha256`
- **WHEN** the projection job runs
- **THEN** `projection_status` becomes `done`
