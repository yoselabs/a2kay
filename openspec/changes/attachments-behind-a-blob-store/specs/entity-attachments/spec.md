## MODIFIED Requirements

### Requirement: An entity carries zero or more raw attachments

The system SHALL allow any entity to carry `0..N` raw file attachments, recorded in the entity's frontmatter as an `attachments` list of entries `{name, media_type, size, sha256, role, keep}`. `sha256` is the lowercase hex SHA-256 of the stored bytes; `keep` says what of the attachment can be restored (`all_versions` or `latest`). Attachments are stored **unconverted** in the entity's own folder, next to its note, for both `keep` values, and are never promoted to separate entities. An entity with no `attachments` list has no attachments. `role` is an advisory label (e.g. `source`, `supporting`, `export`) that also selects the kind's `keep` for the attachment (ontology-engine). An entry written before this change, lacking `sha256` or `keep`, SHALL still read and download; a missing `keep` reads as the file-type default.

#### Scenario: An entity records multiple attachments

- **GIVEN** an entity `(type="call", id="c1")`
- **WHEN** two files are attached to it
- **THEN** its frontmatter `attachments` lists both, each with its `name`, `media_type`, `size`, `sha256`, `role` and `keep`
- **AND** neither file was converted and no stub entity was created

#### Scenario: The recorded hash is the hash of the stored bytes

- **WHEN** a file whose SHA-256 is `h` is attached
- **THEN** the entry's `sha256` is `h`

#### Scenario: A pre-change entry still downloads

- **GIVEN** an entity whose `attachments` entry has no `sha256` and no `keep`
- **WHEN** `entity.download` is called for it
- **THEN** the bytes are returned

### Requirement: create and update attach a local file by path, guarded

The system SHALL accept an optional `file_path` (a string naming a file on the server's
own filesystem) plus optional `attachment_name`, `attachment_media_type`,
`attachment_role`, and `attachment_keep` (`all_versions` or `latest`) on `entity.create` and
`entity.update`; when present it reads that file and stores its bytes as a raw attachment of
the (new or existing) entity, upserting the entry in its `attachments` frontmatter.
`attachment_name` SHALL default to the basename of `file_path`. `attachment_keep`, when
given, SHALL override the `keep` the kind declares for the role; any other value is
refused with `invalid_attachment_keep`.

Before reading any bytes, the system SHALL assert the path `is_file()` — rejecting a
directory, a FIFO, or a device node with `attachment_not_a_file` — and SHALL reject a file
whose `stat()` size exceeds the attachment store cap with `attachment_too_large`. Neither
check may be deferred until after the file is in memory.

Before writing, the system SHALL sanitize `attachment_name` to a bare basename — rejecting
an empty name, `.`/`..`, or a name containing a path separator (`invalid_attachment_name`)
— SHALL normalize it to Unicode NFC, SHALL reject a name that differs from an existing
attachment name of the same entity only by letter case or Unicode normalization
(`attachment_name_collision`), SHALL reject a media type outside the allowlist
(`attachment_type_not_allowed`), and SHALL assert the computed storage path is inside the
entity's directory before writing.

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

- **WHEN** a file is attached as `Résumé.pdf` (decomposed accents)
- **THEN** the entry's `name` is `Résumé.pdf` in NFC form and the bytes are stored under that name

#### Scenario: A name differing only by case is refused

- **GIVEN** an entity with an attachment named `Report.pdf`
- **WHEN** a file is attached to it as `report.pdf`
- **THEN** it fails with `attachment_name_collision`
- **AND** the existing attachment is unchanged

#### Scenario: A write overrides the kind's keep

- **GIVEN** a kind whose `supporting` role keeps `latest`
- **WHEN** a file is attached with `attachment_role="supporting"` and `attachment_keep="all_versions"`
- **THEN** the entry's `keep` is `all_versions`

### Requirement: Attaching the same name twice upserts rather than appends

The system SHALL, when storing an attachment whose `name` already appears in the entity's
`attachments` frontmatter, replace that entry in place rather than appending a second one,
and SHALL store the new bytes at the same path. Re-ingesting the same file therefore leaves
the entity byte-identical and keeps `entity.download` unambiguous. This is a precondition for
any repeating ingress: an appending `_attach` poisons the entity so that every name-less
`download` afterwards fails `ambiguous_attachment`.

When the new bytes differ from the stored ones (different `sha256`) and the replaced
attachment keeps `latest`, the system SHALL move the previous bytes to the trash before
writing the new ones; an `all_versions` predecessor is recoverable from history. When the
bytes are identical, nothing is moved and nothing is rewritten.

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
- **AND** nothing was moved to the trash

#### Scenario: Replaced latest-only bytes go to the trash

- **GIVEN** a `latest` attachment `scan.png` of entity `(type="note", id="n1")`
- **WHEN** different bytes are attached under the same name
- **THEN** the previous bytes are under `.a2kay/trash/`, recoverable
- **AND** the entity's `scan.png` holds the new bytes

## ADDED Requirements

### Requirement: Attachment bytes sit behind a blob store

The system SHALL store, read, check and remove attachment bytes only through one blob-store
contract with five operations: put, get, exists, move to trash, and verify. Callers above
the file storage SHALL NOT learn how or where a `keep` value keeps its bytes (git, LFS,
gitignored file, external backup, memory). Every blob-store implementation SHALL return the
same result types for the same operation, and the in-memory implementation SHALL satisfy the
same contract tests as the file implementation.

#### Scenario: The memory store and the file store agree

- **GIVEN** the blob-store contract tests
- **WHEN** they run against the in-memory implementation and against the file implementation
- **THEN** both pass with identical results for put, get, exists, move to trash and verify

#### Scenario: Put reports the hash it stored

- **WHEN** bytes are put into the blob store
- **THEN** the result carries their size and `sha256`

### Requirement: An attachment's keep decides which of its versions can be restored

The system SHALL give every stored attachment one `keep` value:

- `all_versions` — every past version is restorable: the bytes are versioned in the vault's
  history together with the entity file.
- `latest` — only the current file is restorable: the bytes are kept out of the repository,
  beside it in the vault folder, and covered by a separate backup; the manifest entry (always
  in history) records what existed through its `sha256`.

`keep` SHALL be chosen, in order: the write's `attachment_keep`; else the `keep` the kind
declares for the attachment's role; else the file-type default. The file-type default SHALL
be `all_versions` for a text file and `latest` for audio, video and every other binary file.
A file is text when its media type is textual (`text/*`, `application/json`, YAML, XML, TOML,
or a `+json`/`+xml` type; CSV and markdown are `text/*`) and its first 8 KiB contain no NUL
byte; every other file is binary. Files adopted from the drop folder SHALL resolve `keep` the
same way. The entity file carrying the manifest SHALL be in history for both values.

#### Scenario: A kind marks a role all_versions

- **GIVEN** a kind `genome_report` declaring `attachment_roles: {source: {keep: all_versions}}`
- **WHEN** a file is attached to one of its entities with role `source`
- **THEN** the entry's `keep` is `all_versions`
- **AND** the bytes are committed with the entity file

#### Scenario: A binary file keeps only the latest by default

- **GIVEN** a kind that declares no attachment `keep`
- **WHEN** a `.wav` recording is attached with no `attachment_keep`
- **THEN** the entry's `keep` is `latest`
- **AND** the bytes are not committed, while the entity file carrying the entry is

#### Scenario: A text file keeps all versions by default

- **GIVEN** a kind that declares no attachment `keep`
- **WHEN** a `notes.csv` file is attached with no `attachment_keep`
- **THEN** the entry's `keep` is `all_versions`
- **AND** the bytes are committed as ordinary git content

#### Scenario: A text-typed file holding NUL bytes is binary

- **WHEN** a file with media type `text/plain` whose first 8 KiB contain a NUL byte is attached with no `attachment_keep`
- **THEN** the entry's `keep` is `latest`

#### Scenario: A dropped genome file follows the defaults

- **GIVEN** the `dropped_file` kind declares no `keep` for its `source` role
- **WHEN** `genome.vcf.gz` is adopted from the drop folder
- **THEN** its entry's `keep` is `latest` and the bytes are not committed

### Requirement: Binary bytes kept at all versions are stored through git LFS

The system SHALL commit `all_versions` text bytes as ordinary git content and SHALL commit
every `all_versions` binary file through git LFS, with no size threshold, keeping the file at
its path in the entity's folder. Audio, video and binary bytes SHALL NOT enter the repository
as ordinary git content by any write the system makes. Which paths go through LFS SHALL be
derived from the manifests and listed by exact path, so that moving an entity keeps its
binary `all_versions` files in LFS. When git LFS is not available, the system SHALL NOT
commit a binary file as ordinary git content: it SHALL leave it uncommitted, keep the bytes on
disk, and report the history as degraded.

#### Scenario: A binary kept at all versions goes through LFS

- **GIVEN** an `all_versions` attachment `scan.png` of 40 KB
- **WHEN** the write that stored it is committed
- **THEN** the committed blob at its path is an LFS pointer and the working-tree file holds the real bytes
- **AND** `.gitattributes` names that exact path with the LFS filter

#### Scenario: A text file kept at all versions is ordinary git content

- **WHEN** an `all_versions` attachment `data.json` of 200 KB is committed
- **THEN** the committed blob is the file's bytes

#### Scenario: Moving an entity keeps its binaries in LFS

- **GIVEN** an entity with a binary `all_versions` attachment
- **WHEN** the entity is moved to a new parent
- **THEN** the attachment at its new path is committed as an LFS pointer

#### Scenario: Without LFS a binary is not committed raw

- **GIVEN** git LFS is not installed
- **WHEN** a binary `all_versions` attachment is stored
- **THEN** the bytes are on disk, the file is not committed, and history reports degraded

### Requirement: Latest-only bytes never enter the repository

The system SHALL NOT stage or commit `latest` bytes, by any commit path, and SHALL keep them
in the entity's folder where the vault's git configuration ignores them, so a backup of the
vault folder covers them at a stable path.

#### Scenario: A latest-only file stays out of every commit

- **GIVEN** a `latest` attachment `mic.wav`
- **WHEN** the verb commit and any batch commit run
- **THEN** no commit contains `mic.wav`

### Requirement: Latest-only bytes are covered by a separate backup

The system SHALL be deployed with a backup, separate from the repository, that covers every
`latest` attachment in the vault folder, and the operator documentation SHALL describe how to
restore it. A restore SHALL be checkable with `admin.verify_attachments`.

#### Scenario: A restored backup verifies

- **GIVEN** a vault clone with its `latest` bytes restored from the backup
- **WHEN** `a2kay admin verify_attachments` runs
- **THEN** no `latest` entry is reported `missing` or `mismatch`

### Requirement: Removing an entity never unlinks attachment bytes

The system SHALL, when an entity is deleted, remove its attachment folder together with its
note: `all_versions` bytes are deleted as part of the recorded delete (recoverable from
history), and `latest` bytes SHALL be moved to `.a2kay/trash/`, never unlinked. No
attachment folder SHALL be left orphaned beside a deleted note. There is no purge verb.

#### Scenario: Delete leaves nothing orphaned and nothing lost

- **GIVEN** an entity with one `all_versions` and one `latest` attachment
- **WHEN** `entity.delete` is called for it
- **THEN** its attachment folder no longer exists in the vault
- **AND** the `all_versions` file is recoverable from the delete commit's parent
- **AND** the `latest` file's bytes are under `.a2kay/trash/`

### Requirement: The manifest is verifiable against the bytes

The system SHALL offer an operator verb `admin.verify_attachments` (CLI
`a2kay admin verify_attachments`) that compares every manifest entry in the vault with the
bytes in the blob store and reports, per entry, one of: `ok`, `missing` (no bytes),
`mismatch` (bytes whose SHA-256 differs from `sha256`, including an LFS pointer standing in
for the bytes), `unhashed` (entry has no `sha256`), or `misclassified` (bytes present but
committed or ignored against their `keep`). It SHALL also report attachment files present
in an attachment folder but absent from its manifest (`unrecorded`). Verification SHALL write
nothing unless the operator passes `backfill`, which records `sha256` and `keep` for
`unhashed` entries whose bytes are present, through the normal write path.

#### Scenario: A missing latest-only file is reported

- **GIVEN** a `latest` entry whose bytes were not restored from backup
- **WHEN** `a2kay admin verify_attachments` runs
- **THEN** the report lists that entry as `missing`
- **AND** no file was written

#### Scenario: A pointer file is a mismatch

- **GIVEN** an `all_versions` entry whose working-tree file is an unsmudged LFS pointer
- **WHEN** verification runs
- **THEN** the entry is reported `mismatch`

#### Scenario: Backfill records hashes for old entries

- **GIVEN** an entry with no `sha256` whose bytes are present
- **WHEN** verification runs with `backfill`
- **THEN** the entry gains `sha256` and `keep`, and the write is committed like any other

### Requirement: Changing an attachment's keep is explicit

The system SHALL change an existing attachment's `keep` only through the operator verb
`admin.set_attachment_keep(type, id, name, keep)`, which moves the bytes in or out of the
repository in place, updates the entry's `keep`, and records it as one write. A change to a
kind's declared `keep` SHALL affect only later writes; bytes already committed stay in
history, and bytes already outside the repository stay outside, until changed by the verb.
Changing from `all_versions` to `latest` SHALL stop tracking the file without removing earlier
versions from history.

#### Scenario: Changing the kind does not move existing bytes

- **GIVEN** a `latest` `source` attachment of a kind
- **WHEN** the kind's `source` role is changed to `all_versions`
- **THEN** the existing attachment is still `latest` and uncommitted

#### Scenario: Changing to all_versions commits the bytes

- **GIVEN** a `latest` attachment `genome.vcf.gz`
- **WHEN** `admin.set_attachment_keep(..., name="genome.vcf.gz", keep="all_versions")` runs
- **THEN** its entry's `keep` is `all_versions` and the bytes are in the resulting commit as an LFS pointer

#### Scenario: Changing to latest keeps old versions

- **GIVEN** an `all_versions` attachment with two committed versions
- **WHEN** its `keep` is changed to `latest`
- **THEN** the file is no longer tracked and stays on disk
- **AND** both earlier versions are still readable from history
