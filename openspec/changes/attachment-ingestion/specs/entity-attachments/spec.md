## MODIFIED Requirements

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

## ADDED Requirements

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

## REMOVED Requirements

### Requirement: create and update attach inline bytes, guarded

**Reason**: The inline `file: bytes` param is an agent-facing footgun. An LLM caller cannot
produce raw bytes; passing it a **path string** silently UTF-8-encodes that string and
writes the literal path as the file's content — a corruption hit repeatedly during the K
migration. Base64 through the model's context is also a token blowup with a ~10 KB
practical ceiling, which cannot carry a PDF. Per ADR 0034 clause ⑤ the public inline-bytes
ingress is deleted outright; `bytes` survives only as the internal parameter of the
`_attach` sink, fed by whichever ingress ran.

**Migration**: Use `file_path` (see "create and update attach a local file by path,
guarded") when the file is on the server's own machine, or drop the file into the
configured inbox directory for the adopt-sweep (attachment-inbox) when it is not.
