## REMOVED Requirements

### Requirement: download is node-scoped, named, and format-shaped

**Reason**: `download` is merged with `fetch_resource` into the `attachment` tool
(resource-retrieval: "The attachment tool returns an attachment's bytes or its link").
**Migration**: `download(type="call", id="c1", name="mic.wav", format="link")` becomes
`attachment(ref="call/c1", name="mic.wav", format="link")`.

## MODIFIED Requirements

### Requirement: create and update attach a local file by path, guarded

The system SHALL accept an optional `attach` object on `create` and `update`, carrying
`local_file` (a file on the server's own filesystem) and optional `name`, `media_type`, `role`
and `storage` (`history` or `backup`); when present it reads that file and stores its bytes as a
raw attachment of the (new or existing) entity, upserting the entry in the entity's attachment
list. `name` SHALL default to the basename of `local_file`. `storage`, when given, SHALL
override the storage class the kind declares for the role; any other value is refused with
`invalid_argument` (`details.argument == "attach.storage"`).

Before reading any bytes, the system SHALL assert the file is a regular file — rejecting a
directory, a FIFO, or a device node with `invalid_argument` (`details.argument == "attach.local_file"`) — and SHALL reject a file whose
stat size exceeds the attachment store cap with `attachment_too_large`. Neither check may be
deferred until after the file is in memory.

Before writing, the system SHALL sanitize `name` to a bare basename — rejecting an empty name,
`.`/`..`, or a name containing a path separator (`invalid_argument`, `details.argument == "attach.name"`) — SHALL normalize it
to Unicode NFC, SHALL reject a name that differs from an existing attachment name of the same
entity only by letter case or Unicode normalization (`attachment_name_collision`), SHALL reject a
media type outside the allowlist (`invalid_argument`, `details.argument == "attach.media_type"` with `details.allowed`), and SHALL assert the storage
location is inside the entity's own attachment area before writing.

#### Scenario: Attaching a local file to an existing entity

- **GIVEN** an existing entity `project/136` and a file `/tmp/deck.pptx`
- **WHEN** `update(ref="project/136", attach={"local_file": "/tmp/deck.pptx"})` is called
- **THEN** the file's bytes are stored as attachment `deck.pptx` of the entity
- **AND** the entity's `meta.attachments` gains an entry for `deck.pptx`
- **AND** the file was not converted

#### Scenario: A path that is not a regular file is rejected before any read

- **WHEN** `attach.local_file` names a directory, a FIFO, or a device node
- **THEN** it fails with `invalid_argument` naming `attach.local_file`
- **AND** the system never opens it for reading

#### Scenario: An oversized file is rejected on its stat size, not after reading

- **GIVEN** a file whose size exceeds the attachment store cap
- **WHEN** it is passed as `attach.local_file`
- **THEN** it fails with `attachment_too_large`
- **AND** the file's contents were never read into memory

#### Scenario: A traversal-bearing attachment name is rejected

- **WHEN** an attach is called with `name="../../etc/evil"`
- **THEN** it fails with `invalid_argument` naming `attach.name`
- **AND** nothing is written outside the entity's attachment area

#### Scenario: A disallowed media type is rejected

- **WHEN** an attach resolves to a media type that is not in the allowlist
- **THEN** it fails with `invalid_argument` naming `attach.media_type`
- **AND** no attachment is stored

#### Scenario: A decomposed name is stored composed

- **WHEN** a file is attached as `Résumé.pdf` (decomposed accents)
- **THEN** the entry's `name` is `Résumé.pdf` in NFC form and the bytes are stored under that name

#### Scenario: A name differing only by case is refused

- **GIVEN** an entity with an attachment named `Report.pdf`
- **WHEN** a file is attached to it as `report.pdf`
- **THEN** it fails with `attachment_name_collision`
- **AND** the existing attachment is unchanged

#### Scenario: A write overrides the kind's storage class

- **GIVEN** a kind whose `supporting` role is `backup`
- **WHEN** a file is attached with `attach={"local_file": P, "role": "supporting", "storage": "history"}`
- **THEN** the entry's `storage` is `history`

### Requirement: Attaching the same name twice upserts rather than appends

The system SHALL, when storing an attachment whose `name` already appears in the entity's
attachment list, replace that entry in place rather than appending a second one, and SHALL
store the new bytes under the same name. Re-ingesting the same file therefore leaves the entity
unchanged and keeps `attachment` unambiguous. This is a precondition for any repeating ingress:
an appending attach poisons the entity so that every name-less `attachment` call afterwards
fails `ambiguous_attachment`.

When the new bytes differ from the stored ones (different `sha256`) and the replaced
attachment is `backup` class, the system SHALL move the previous bytes to the trash before
writing the new ones; a `history`-class predecessor is recoverable from history. When the
bytes are identical, nothing is moved and nothing is rewritten.

#### Scenario: Re-attaching the same name does not duplicate the entry

- **GIVEN** an entity that already has an attachment named `report.pdf`
- **WHEN** a different file is attached under the same `name="report.pdf"`
- **THEN** the entity's `meta.attachments` still contains exactly one entry named `report.pdf`
- **AND** that entry's `size`, `media_type` and `sha256` reflect the new file
- **AND** a name-less `attachment` call on that entity still succeeds

#### Scenario: Repeated ingestion of one file is idempotent

- **WHEN** the same file is attached to the same entity three times
- **THEN** the entity's attachment list has one entry for it
- **AND** the entity's stored bytes are identical to a single ingest
- **AND** nothing was moved to the trash

#### Scenario: Replaced backup-class bytes go to the trash

- **GIVEN** a `backup`-class attachment `scan.png` of entity `note/n1`
- **WHEN** different bytes are attached under the same name
- **THEN** the previous bytes are in the trash, recoverable
- **AND** the entity's `scan.png` holds the new bytes
