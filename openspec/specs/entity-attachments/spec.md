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

Before writing, the system SHALL:
- sanitize `attachment_name` to a bare basename, rejecting an empty name, `.`/`..`, or a name
  containing a path separator (`invalid_attachment_name`);
- normalize the name to Unicode NFC;
- reject a name that differs from an existing attachment name of the same entity only by
  letter case or Unicode normalization (`attachment_name_collision`);
- reject a media type outside the allowlist (`attachment_type_not_allowed`);
- reject a text-named file (its extension is one of the text extensions) whose first 8 KiB
  contain a NUL byte (`attachment_binary_as_text`);
- in a vault under git, reject a file that is not text-named when git LFS is not available
  (`lfs_missing`);
- assert the computed storage path is inside the entity's directory.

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

#### Scenario: A decomposed name is stored composed

- **WHEN** a file is attached as `Résumé.pdf` written with decomposed accents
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
`attachments` frontmatter, replace that entry in place rather than appending a second one,
and SHALL overwrite the stored bytes at the same path; the previous version stays in history.
When the new bytes have the same `sha256` as the stored ones, the system SHALL write nothing.
Re-ingesting the same file therefore leaves the entity byte-identical and keeps
`entity.download` unambiguous. This is a precondition for any repeating ingress: an
appending `_attach` poisons the entity so that every name-less `download` afterwards fails
`ambiguous_attachment`.

#### Scenario: Re-attaching the same name does not duplicate the entry

- **GIVEN** an entity that already has an attachment named `report.pdf`
- **WHEN** a different file is attached under the same `attachment_name="report.pdf"`
- **THEN** the `attachments` frontmatter still contains exactly one entry named `report.pdf`
- **AND** that entry's `size`, `media_type` and `sha256` reflect the new file
- **AND** a name-less `entity.download` on that entity still succeeds

#### Scenario: Repeated ingestion of one file is idempotent

- **WHEN** the same file is attached to the same entity three times
- **THEN** the entity's `attachments` list has one entry for it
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
