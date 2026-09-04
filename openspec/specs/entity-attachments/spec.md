# entity-attachments Specification

## Purpose
An entity carries zero or more named raw attachments alongside its markdown. Attaching is by local path and guarded; the same name twice upserts rather than accumulating duplicates; and the original bytes are always kept whatever else is derived from them. Retrieval is node-scoped, named, and format-shaped, and storing a source attachment on a projecting kind is what marks that entity pending for projection.

## Requirements
### Requirement: An entity carries zero or more raw attachments

The system SHALL allow any entity to carry `0..N` raw file attachments, recorded in the entity's frontmatter as an `attachments` list of entries `{name, media_type, size, role}`. Attachments are stored **unconverted** under the entity's own directory and are never promoted to separate entities. An entity with no `attachments` list has no attachments. `role` is an advisory label (e.g. `source`, `supporting`, `export`) with no enforced behavior in this change.

#### Scenario: An entity records multiple attachments

- **GIVEN** an entity `(type="call", id="c1")`
- **WHEN** two files are attached to it
- **THEN** its frontmatter `attachments` lists both, each with its `name`, `media_type`, and `size`
- **AND** neither file was converted and no stub entity was created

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

### Requirement: Storing a source attachment on a projecting kind marks the entity pending

The system SHALL, when `entity.create` or `entity.update` stores a new source attachment on an entity whose kind declares `projection` (ontology-engine), set `projection_status: pending` on that entity within the same write. This is the ingest replacement for the removed `upload` verb: a raw attachment goes in, and projection (attachment-projection) fills the body asynchronously. A kind that does not declare `projection` is unaffected — its attachments are plain sidecars with no status.

#### Scenario: create with a source attachment on a projecting kind marks pending

- **WHEN** `entity.create(type="artifact", file=<bytes>, attachment_name="deck.html")` is called and `artifact` declares projection
- **THEN** the created entity has `projection_status: pending`

#### Scenario: attachment on a non-projecting kind does not add status

- **WHEN** a source attachment is stored on an entity whose kind does not declare projection
- **THEN** the entity has no `projection_status`

### Requirement: create and update attach a local file by path, guarded

The system SHALL accept an optional `file_path` (a string naming a file on the server's
own filesystem) plus optional `attachment_name`, `attachment_media_type`, and
`attachment_role` on `entity.create` and `entity.update`; when present it reads that file
and stores its bytes as a raw attachment of the (new or existing) entity, upserting the
entry in its `attachments` frontmatter. `attachment_name` SHALL default to the basename of
`file_path`.

Before reading any bytes, the system SHALL assert the path `is_file()` — rejecting a
directory, a FIFO, or a device node with `attachment_not_a_file` — and SHALL reject a file
whose `stat()` size exceeds the attachment store cap with `attachment_too_large`. Neither
check may be deferred until after the file is in memory.

Before writing, the system SHALL sanitize `attachment_name` to a bare basename — rejecting
an empty name, `.`/`..`, or a name containing a path separator (`invalid_attachment_name`)
— SHALL reject a media type outside the allowlist (`attachment_type_not_allowed`), and
SHALL assert the computed storage path is inside the entity's directory before writing.

#### Scenario: Attaching a local file to an existing entity

- **GIVEN** an existing entity `(type="project", id="136")` and a file `/tmp/deck.pptx`
- **WHEN** `entity.update(type="project", id="136", file_path="/tmp/deck.pptx")` is called
- **THEN** the file's bytes are stored under the entity's attachments directory as `deck.pptx`
- **AND** the entity's `attachments` frontmatter gains an entry for `deck.pptx`
- **AND** the file was not converted

#### Scenario: A path that is not a regular file is rejected before any read

- **WHEN** `file_path` names a directory, a FIFO, or a device node
- **THEN** it fails with `attachment_not_a_file`
- **AND** the system never opens the path for reading

#### Scenario: An oversized file is rejected on its stat size, not after reading

- **GIVEN** a file whose size exceeds the attachment store cap
- **WHEN** it is passed as `file_path`
- **THEN** it fails with `attachment_too_large`
- **AND** the file's contents were never read into memory

#### Scenario: A traversal-bearing attachment name is rejected

- **WHEN** an attach is called with `attachment_name="../../etc/evil"`
- **THEN** it fails with `invalid_attachment_name`
- **AND** nothing is written outside the entity's directory

#### Scenario: A disallowed media type is rejected

- **WHEN** an attach resolves to a media type that is not in the allowlist
- **THEN** it fails with `attachment_type_not_allowed`
- **AND** no attachment is stored

### Requirement: Attaching the same name twice upserts rather than appends

The system SHALL, when storing an attachment whose `name` already appears in the entity's
`attachments` frontmatter, replace that entry in place rather than appending a second one,
and SHALL overwrite the stored bytes at the same path. Re-ingesting the same file
therefore leaves the entity byte-identical and keeps `entity.download` unambiguous. This
is a precondition for any repeating ingress: an appending `_attach` poisons the entity so
that every name-less `download` afterwards fails `ambiguous_attachment`.

#### Scenario: Re-attaching the same name does not duplicate the entry

- **GIVEN** an entity that already has an attachment named `report.pdf`
- **WHEN** a different file is attached under the same `attachment_name="report.pdf"`
- **THEN** the `attachments` frontmatter still contains exactly one entry named `report.pdf`
- **AND** that entry's `size` and `media_type` reflect the new file
- **AND** a name-less `entity.download` on that entity still succeeds

#### Scenario: Repeated ingestion of one file is idempotent

- **WHEN** the same file is attached to the same entity three times
- **THEN** the entity's `attachments` list has one entry for it
- **AND** the entity's stored bytes are identical to a single ingest

### Requirement: The original is always stored

The system SHALL store the original bytes of every ingested attachment and SHALL NOT offer
an extract-and-discard path. Evidence `basis` derives from the strongest linked evidence
entity, so discarding an original permanently caps extraction at `asserted` and leaves
re-verification nothing to attach.

#### Scenario: Ingest stores the original alongside any derived body

- **WHEN** a file is ingested and later projected into a readable body
- **THEN** the original bytes remain stored as an attachment of the entity

