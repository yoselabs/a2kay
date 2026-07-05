# entity-attachments Specification

## Purpose
TBD - created by archiving change entity-attachments. Update Purpose after archive.
## Requirements
### Requirement: An entity carries zero or more raw attachments

The system SHALL allow any entity to carry `0..N` raw file attachments, recorded in the entity's frontmatter as an `attachments` list of entries `{name, media_type, size, role}`. Attachments are stored **unconverted** under the entity's own directory and are never promoted to separate entities. An entity with no `attachments` list has no attachments. `role` is an advisory label (e.g. `source`, `supporting`, `export`) with no enforced behavior in this change.

#### Scenario: An entity records multiple attachments

- **GIVEN** an entity `(type="call", id="c1")`
- **WHEN** two files are attached to it
- **THEN** its frontmatter `attachments` lists both, each with its `name`, `media_type`, and `size`
- **AND** neither file was converted and no stub entity was created

### Requirement: create and update attach inline bytes, guarded

The system SHALL accept an optional inline `file` (bytes) plus `attachment_name` on `entity.create` and `entity.update`; when present it stores the bytes as a raw attachment of the (new or existing) entity and appends the entry to its `attachments` frontmatter. Before writing, the system SHALL sanitize `attachment_name` to a bare basename — rejecting an empty name, `.`/`..`, or a name containing a path separator (`invalid_attachment_name`) — SHALL reject a payload exceeding the attachment size cap (`attachment_too_large`), SHALL reject a media type outside the allowlist (`attachment_type_not_allowed`), and SHALL assert the computed storage path is inside the entity's directory before writing.

#### Scenario: Attaching a file to an existing entity

- **GIVEN** an existing entity `(type="project", id="136")`
- **WHEN** `entity.update(type="project", id="136", file=<bytes>, attachment_name="deck.pptx")` is called
- **THEN** the bytes are stored under the entity's directory
- **AND** the entity's `attachments` frontmatter gains an entry for `deck.pptx`
- **AND** the file was not converted

#### Scenario: A traversal-bearing attachment name is rejected

- **WHEN** an attach is called with `attachment_name="../../etc/evil"`
- **THEN** it fails with `invalid_attachment_name`
- **AND** nothing is written outside the entity's directory

#### Scenario: An oversized or disallowed-type payload is rejected

- **WHEN** an attach exceeds the size cap, or its media type is not in the allowlist
- **THEN** it fails with `attachment_too_large` or `attachment_type_not_allowed` respectively
- **AND** no attachment is stored

### Requirement: download is node-scoped, named, and format-shaped

The system SHALL, on `entity.download(type, id, name=None, format="bytes")`, return an attachment of that entity. With `name` it returns that attachment; without `name` it returns the sole attachment, or fails `ambiguous_attachment` when the entity has more than one. `format="bytes"` returns the raw bytes, subject to the 1 MiB wire ceiling — an attachment larger than the ceiling is refused with `attachment_too_large_for_wire` (carrying `size`, `limit`, `uri`, and a hint to use `format="link"`), never streamed. `format="link"` returns a `resource_link` (a durable `kay://attachment/{type}/{id}/{name}` handle carrying name, media_type, and size, no bytes) that a client resolves with `fetch_resource`. An entity with no matching attachment returns `no_attachment`.

#### Scenario: Download a named attachment

- **GIVEN** entity `(type="call", id="c1")` has attachments `mic.wav` and `system.wav`
- **WHEN** `entity.download(type="call", id="c1", name="mic.wav")` is called
- **THEN** the response contains the `mic.wav` bytes

#### Scenario: Ambiguous download without a name fails

- **GIVEN** an entity with two attachments
- **WHEN** `entity.download` is called with no `name`
- **THEN** it fails with `ambiguous_attachment`

#### Scenario: format=link returns a resource_link

- **WHEN** `entity.download(..., format="link")` is called
- **THEN** it returns a `resource_link` for the attachment (uri, name, media_type, size) and no bytes

#### Scenario: an over-ceiling bytes download is refused

- **GIVEN** an entity attachment larger than 1 MiB
- **WHEN** `entity.download(..., format="bytes")` is called
- **THEN** it is refused with `attachment_too_large_for_wire`, pointing at `format="link"`

