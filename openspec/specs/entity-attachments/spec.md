# entity-attachments Specification

## Purpose
An entity carries zero or more named raw attachments alongside its markdown. Attaching is by local path and guarded; the same name twice upserts rather than accumulating duplicates; the original bytes are always kept and committed with the entity — text-named files as git content, every other file through git LFS — each entry carrying the SHA-256 of its bytes so the manifest can be verified. Retrieval is node-scoped, named, and format-shaped, and storing a source attachment on a projecting kind is what marks that entity pending for projection.

## Requirements

### Requirement: An entity carries zero or more raw attachments

The system SHALL allow any entity to carry `0..N` raw file attachments, recorded in the entity's frontmatter as an `attachments` list of entries `{name, media_type, size, sha256, role}`. `sha256` is the lowercase hex SHA-256 of the stored bytes. Attachments are stored **unconverted** in the entity's own folder, next to its note, and are never promoted to separate entities. An entity with no `attachments` list has no attachments. `role` is an advisory label (e.g. `source`, `supporting`, `export`). An entry written before `sha256` existed SHALL still read and download.

Every store of entities (the vault's files, and the in-memory store used in tests) SHALL apply the same attachment rules and SHALL return the same entry for the same input.

#### Scenario: An entity records multiple attachments

- **GIVEN** an entity `(type="call", id="c1")`
- **WHEN** two files are attached to it
- **THEN** its frontmatter `attachments` lists both, each with its `name`, `media_type`, `size`, `sha256` and `role`
- **AND** neither file was converted and no stub entity was created

#### Scenario: The recorded hash is the hash of the stored bytes

- **WHEN** a file whose SHA-256 is `h` is attached
- **THEN** the entry's `sha256` is `h`

#### Scenario: A pre-hash entry still downloads

- **GIVEN** an entity whose `attachments` entry has no `sha256`
- **WHEN** `entity.download` is called for it
- **THEN** the bytes are returned

#### Scenario: Both stores record the same entry

- **WHEN** the same bytes, name and role are attached through the file store and through the in-memory store
- **THEN** both return an identical entry

### Requirement: Storing a source attachment on a projecting kind marks the entity pending

The system SHALL, when `entity.create` or `entity.update` stores a new source attachment on an entity whose kind declares `projection` (ontology-engine), set `projection_status: pending` on that entity within the same write. This is the ingest replacement for the removed `upload` verb: a raw attachment goes in, and projection (attachment-projection) fills the body asynchronously. A kind that does not declare `projection` is unaffected — its attachments are plain sidecars with no status.

#### Scenario: create with a source attachment on a projecting kind marks pending

- **WHEN** `entity.create(type="artifact", file=<bytes>, attachment_name="deck.html")` is called and `artifact` declares projection
- **THEN** the created entity has `projection_status: pending`

#### Scenario: attachment on a non-projecting kind does not add status

- **WHEN** a source attachment is stored on an entity whose kind does not declare projection
- **THEN** the entity has no `projection_status`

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
to Unicode NFC, SHALL reject a name that differs from an existing attachment name of the same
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

### Requirement: Attaching the same name twice upserts rather than appends

The system SHALL, when storing an attachment whose `name` already appears in the entity's
attachment list, replace that entry in place rather than appending a second one, and SHALL
store the new bytes under the same name; the previous version stays in history. When the new
bytes have the same `sha256` as the stored ones, the system SHALL write nothing. Re-ingesting
the same file therefore leaves the entity unchanged and keeps `attachment` unambiguous. This is a precondition for any repeating ingress:
an appending attach poisons the entity so that every name-less `attachment` call afterwards
fails `ambiguous_attachment`.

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
- **AND** the second and third attach wrote nothing

### Requirement: The original is always stored

The system SHALL store the original bytes of every ingested attachment and SHALL NOT offer
an extract-and-discard path. Evidence `basis` derives from the strongest linked evidence
entity, so discarding an original permanently caps extraction at `asserted` and leaves
re-verification nothing to attach.

#### Scenario: Ingest stores the original alongside any derived body

- **WHEN** a file is ingested and later projected into a readable body
- **THEN** the original bytes remain stored as an attachment of the entity

### Requirement: Attachments are committed, binaries through git LFS

The system SHALL commit every attachment with its entity. A text-named attachment (one of the
text extensions, compared case-insensitively: `md`, `txt`, `csv`, `tsv`, `json`, `yaml`,
`yml`, `xml`, `toml`, `html`, `htm`, `ndjson`) SHALL be committed as ordinary git content.
Every other attachment SHALL be committed through git LFS, at any size, and kept at its path
in the entity's folder. No write the system makes SHALL commit binary bytes as ordinary git
content. Which paths go through LFS SHALL follow from the path alone (vault-layout), so moving
an entity or committing a hand-dropped file needs no extra step.

#### Scenario: A binary goes through LFS

- **GIVEN** an attachment `scan.png` of 40 KB
- **WHEN** the write that stored it is committed
- **THEN** the committed blob at its path is an LFS pointer and the working-tree file holds the real bytes

#### Scenario: A text attachment is ordinary git content

- **WHEN** an attachment `data.json` is committed
- **THEN** the committed blob is the file's bytes

#### Scenario: Moving an entity keeps its binaries in LFS

- **GIVEN** an entity with a binary attachment
- **WHEN** the entity is moved to a new parent
- **THEN** the attachment at its new path is committed as an LFS pointer

#### Scenario: A hand-dropped binary goes through LFS

- **GIVEN** a PDF of 5 MB copied by hand into an entity's attachment folder
- **WHEN** the watcher or the workspace sweep commits it
- **THEN** it is committed as an LFS pointer

### Requirement: The manifest is verifiable against the bytes

The system SHALL offer an operator verb `admin.verify_attachments` (CLI
`a2kay admin verify_attachments`) that compares every manifest entry in the vault with the
bytes on disk and reports, per entry, one of:
- `ok`;
- `missing`: no bytes;
- `mismatch`: bytes whose SHA-256 differs from `sha256`, including an LFS pointer standing in
  for the bytes;
- `unhashed`: the entry has no `sha256`;
- `binary_as_text`: text-named bytes holding a NUL in the first 8 KiB.

It SHALL also report files present in an attachment folder but absent from its manifest
(`unrecorded`), and the total size of the attachments committed through LFS. Verification
SHALL write nothing unless the operator passes `backfill`. With `backfill`, it records
`sha256` for `unhashed` entries whose bytes are present, through the normal write path, as
one commit. The CLI SHALL exit non-zero when any entry is not `ok`.

#### Scenario: A missing file is reported

- **GIVEN** an entry whose bytes are not on disk
- **WHEN** `a2kay admin verify_attachments` runs
- **THEN** the report lists that entry as `missing`
- **AND** no file was written

#### Scenario: A pointer file is a mismatch

- **GIVEN** an entry whose working-tree file is an unfetched LFS pointer
- **WHEN** verification runs
- **THEN** the entry is reported `mismatch`

#### Scenario: An unrecorded file is reported

- **GIVEN** a file in an entity's attachment folder that its manifest does not list
- **WHEN** verification runs
- **THEN** the report lists it as `unrecorded`

#### Scenario: Backfill records hashes for old entries

- **GIVEN** an entry with no `sha256` whose bytes are present
- **WHEN** verification runs with `backfill`
- **THEN** the entry gains `sha256`, and the write is committed like any other

### Requirement: A local file is attached only from an allowed folder

`attach.local_file` SHALL be resolved, following `..` and symbolic links, before the file is opened,
and SHALL be read only when the resolved path lies inside the vault, inside a folder listed in
`A2KAY_ATTACH_DIRS` (`os.pathsep`-separated; default `~/Documents/Drop` and `~/Downloads`), or
inside the configured inbox folder. Any other path SHALL be refused `invalid_argument` with reason
`attachment_path_not_allowed` and `details.allowed` listing the allowed folders.

#### Scenario: A file outside the allowed folders is refused
- **GIVEN** `A2KAY_ATTACH_DIRS` names one folder
- **WHEN** a create attaches a file outside it and outside the vault
- **THEN** the create is refused `attachment_path_not_allowed` and nothing is written

#### Scenario: A symlink out of an allowed folder is refused
- **GIVEN** a symlink inside an allowed folder pointing at a file outside
- **WHEN** a create attaches the symlink
- **THEN** the create is refused `attachment_path_not_allowed`

### Requirement: A refused attachment writes nothing

`create(attach=…)` and `update(attach=…)` SHALL read and check the attachment against every rule
before writing anything. When the attachment is refused, the call SHALL write nothing: no entity is
created, and an update changes no field, body or parent.

#### Scenario: A create with a refused attachment leaves no entity
- **WHEN** a create attaches a file outside the allowed folders
- **THEN** it is refused `attachment_path_not_allowed` and the count of entities of that type is unchanged

#### Scenario: An update with a refused attachment changes nothing
- **WHEN** an update sets a title and attaches a file of a refused type
- **THEN** it is refused and the title is unchanged

### Requirement: A JSON-lines file is attached as ndjson

A file named `*.jsonl` or `*.ndjson`, attached with no declared media type, SHALL be stored as
`application/x-ndjson`, and the media-type allowlist SHALL accept `application/x-ndjson`.

#### Scenario: A jsonl file attaches without a declared type

- **WHEN** `entities.jsonl` is attached to an entity with no `media_type`
- **THEN** the attachment is stored with `media_type` `application/x-ndjson`
