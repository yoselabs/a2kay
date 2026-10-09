## MODIFIED Requirements

### Requirement: create and update attach a local file by path, guarded

The system SHALL accept an optional `attach` object on `create` and `update`, carrying
`local_file` (a file on the server's own filesystem) and optional `name`, `media_type` and
`role`; when present it reads that file and stores its bytes as a raw attachment of the (new or
existing) entity, upserting the entry in the entity's attachment list. `name` SHALL default to
the basename of `local_file`.

Before reading any bytes, the system SHALL assert the file is a regular file — rejecting a
directory, a FIFO, or a device node with `invalid_argument` (`details.argument == "attach.local_file"`) — and SHALL reject a file whose
stat size exceeds the attachment store cap with `attachment_too_large`. Neither check may be
deferred until after the file is in memory.

Before writing, the system SHALL sanitize `name` to a bare basename — rejecting an empty name,
`.`/`..`, or a name containing a path separator (`invalid_argument`, `details.argument == "attach.name"`) — SHALL normalize it
to Unicode NFC, SHALL reject a name that is a secret file's (`secret_file_name`; vault-history
lists the names) ahead of the collision and media-type checks, SHALL reject a name that differs from an existing attachment name of the same
entity only by letter case or Unicode normalization (`attachment_name_collision`), SHALL reject a
media type outside the allowlist (`invalid_argument`, `details.argument == "attach.media_type"` with `details.allowed`), SHALL reject a
text-named file whose first 8 KiB contain a NUL byte (`attachment_binary_as_text`), SHALL, in a
vault under git, reject a file that is not text-named when git LFS is not available
(`lfs_missing`), and SHALL assert the storage location is inside the entity's own attachment
area before writing.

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

#### Scenario: Binary bytes under a text name are refused

- **WHEN** a file named `data.csv` whose first 8 KiB contain a NUL byte is attached
- **THEN** it fails with `attachment_binary_as_text`
- **AND** no attachment is stored

#### Scenario: A binary is refused when LFS is missing

- **GIVEN** a vault under git on a machine without git LFS
- **WHEN** `scan.png` is attached
- **THEN** it fails with `lfs_missing`
- **AND** nothing is written

#### Scenario: A file named like a secret file is refused before anything is written

- **GIVEN** an existing entity `project/7` and a local file `.env`
- **WHEN** `update(ref="project/7", attach={"local_file": ".env"})` is called
- **THEN** it fails with `secret_file_name`, `details.pattern == ".env"`,
  `details.argument == "attach.name"`, and a message telling the caller to rename the file
- **AND** no attachment is stored and the entity is unchanged

#### Scenario: A create with a private key attached creates nothing

- **WHEN** `create` is called with `attach={"local_file": "id_rsa"}`
- **THEN** it fails with `secret_file_name`
- **AND** no entity and no file is written

#### Scenario: A name that only mentions a secret is attached

- **WHEN** a file named `meeting-token-notes.txt` is attached
- **THEN** it is stored and committed like any other attachment
