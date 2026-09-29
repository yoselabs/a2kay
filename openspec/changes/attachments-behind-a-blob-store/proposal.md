## Why

Some attachments are critical — DNA sequencing data, original source documents — and must keep
every version; most are bulk (52 GB of call audio in the owner's vault) and must not be. Today
the engine writes attachment bytes straight to disk with no notion of which is which, keeps no
content hash, unlinks nothing on delete but leaves the `*.attachments/` directory orphaned, and
scaffolds a `.gitattributes` for a layout (`raw/**`, `artifacts/**`) that no longer exists.
The owner's rule: whatever stores the bytes is an implementation behind a contract the engine
does not know; git LFS is acceptable. This lands after `server-owned-history`, which gives
every write one commit.

## What Changes

- Attachment bytes go through a `BlobStore` port (put, get, exists, move to trash, verify). The
  engine records only the manifest entry `{name, media_type, size, sha256, role, keep}` in the
  entity file; the entity file is always in git.
- Each attachment carries `keep`, named by what can be restored:
  - `all_versions` — every past version is restorable. Text files are committed as plain git
    content; binary files are committed through git LFS (every binary in this class, no size
    threshold).
  - `latest` — only the current file is restorable. Bytes stay beside the repo (gitignored),
    covered by a separate restic backup; the manifest's `sha256` (in git) records what existed.
- A kind may set `keep` per attachment role (`keep` on the role in its ontology). A write may
  override it (`attachment_keep` on `create`/`update`). With neither, by file type: text files
  `all_versions`; audio, video and every other binary `latest`. Audio, video and binary bytes
  never enter the repository itself unless marked `all_versions`, and then only through LFS.
- Drop-folder (inbox) files follow the same defaults.
- Bytes stay in the entity's folder next to the note for both settings, so Obsidian keeps working.
- `a2kay admin verify_attachments` compares every manifest entry with the bytes on disk.
- Deleting an entity, or replacing an attachment's bytes, never unlinks out-of-git bytes: they
  move to `.a2kay/trash/`. In-git bytes are deleted as a recorded commit. No purge verb.
- Attachment names are NFC-normalized; a name differing from an existing one only by case or
  Unicode normalization is refused.
- `.gitattributes` and `.gitignore` carry an a2kay-managed block for the real attachment layout,
  merged into existing files without touching lines outside the block. LFS lines are generated
  per path for binary `all_versions` files (git matches attributes by path).
- An explicit operator verb changes an attachment's `keep`. `keep` decides only new writes and
  explicit changes: bytes already tracked in the owner's vault stay in history as they are.
- A restic job backs up the `latest` bytes; today the owner's `Calls/` folder is gitignored and
  backed up by nothing.
- Projection refuses a source whose bytes do not match the manifest hash (catches an LFS pointer
  file standing in for the real bytes).
- ADR 0040 records the decision.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `entity-attachments`: manifest gains `sha256` and `keep`; bytes behind a blob store;
  `keep: all_versions | latest` with file-type defaults; per-write override; name
  normalization; trash instead of unlink; verify and `set_attachment_keep` verbs.
- `ontology-engine`: a kind declares `keep` per attachment role.
- `attachment-projection`: projection reads only source bytes that match the manifest hash.
- `vault-layout`: `.gitattributes`/`.gitignore` describe the real attachment layout through a
  managed block; `.a2kay/trash/` is a retained, non-indexed, non-committed area.

## Impact

- Code: `services/files/attachments.py` becomes the file-storage side of the port;
  new `services/blob_store.py` (port + in-memory adapter), `all_versions` and `latest` halves under
  `services/files/`; `services/files/store.py` (`attach`, `remove`, `move`);
  `services/entity_store_memory.py` (uses the in-memory adapter); `core/attachments.py`
  (NFC, collision check); `core/schema.py` (role `keep`); `core/layout.py`
  (managed blocks); `routers/entity.py` (`attachment_keep` param); `routers/admin.py`
  (`verify_attachments`, `set_attachment_keep`); `bootstrap/jobs/project_attachment.py`.
- Wire: one new optional argument on `entity.create`/`entity.update`; two new admin verbs.
  Manifest entries gain two keys; old entries without them still read.
- Depends on `server-owned-history` (the write scope and `History` port stage and commit the
  paths this change touches).
- Operator: binary `all_versions` files need `git-lfs` installed and GitHub LFS quota on the
  private remote (approved by the owner). `latest` bytes need the restic job this change sets
  up.

## Order

Depends on `server-owned-history`; followed by `entity-is-fields-and-meta` (the vault migration, bead a2kay-e2l, runs between them). Binding implement/archive order: 1 `server-owned-history` → 2 `attachments-behind-a-blob-store` → vault migration → 3 `entity-is-fields-and-meta` → 4 `links-as-values` → 5 `error-catalogue` → 6 `mcp-wire-v2`.
