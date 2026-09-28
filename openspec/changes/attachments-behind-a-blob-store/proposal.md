## Why

Some attachments are critical — DNA sequencing data, original source documents — and must be
in history; most are bulk (52 GB of call audio in the owner's vault) and must not be. Today
the engine writes attachment bytes straight to disk with no notion of which is which, keeps no
content hash, unlinks nothing on delete but leaves the `*.attachments/` directory orphaned, and
scaffolds a `.gitattributes` for a layout (`raw/**`, `artifacts/**`) that no longer exists.
The owner's rule: whatever stores the bytes is an implementation behind a contract the engine
does not know; git LFS is acceptable. This lands after `server-owned-history`, which gives
every write one commit.

## What Changes

- Attachment bytes go through a `BlobStore` port (put, get, exists, move to trash, verify). The
  engine records only the manifest entry `{name, media_type, size, sha256, role, storage}` in the
  entity file; the entity file is always in git.
- Two storage classes, chosen per attachment:
  - `history` — bytes are versioned in git; above 1 MiB they are stored through git LFS.
  - `backup` — bytes stay out of git (gitignored), covered by an external backup (e.g. restic);
    the manifest's `sha256` records what existed.
- A kind may set a storage class per attachment role (`attachment_storage` in its ontology). A
  write may override it (`attachment_storage` on `create`/`update`). With neither: `backup`.
- Bytes stay in the entity's folder next to the note in both classes, so Obsidian keeps working.
- `a2kay admin verify_attachments` compares every manifest entry with the bytes on disk.
- Deleting an entity, or replacing an attachment's bytes, never unlinks out-of-git bytes: they
  move to `.a2kay/trash/`. In-git bytes are deleted as a recorded commit. No purge verb.
- Attachment names are NFC-normalized; a name differing from an existing one only by case or
  Unicode normalization is refused.
- `.gitattributes` and `.gitignore` carry an a2kay-managed block for the real attachment layout,
  merged into existing files without touching lines outside the block.
- An explicit operator verb reclassifies an attachment between classes. The class decides only
  new writes and explicit reclassification: bytes already tracked in the owner's vault stay in
  history as they are.
- Projection refuses a source whose bytes do not match the manifest hash (catches an LFS pointer
  file standing in for the real bytes).
- ADR 0040 records the decision.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `entity-attachments`: manifest gains `sha256` and `storage`; bytes behind a blob store; two
  storage classes; per-write override; name normalization; trash instead of unlink; verify and
  reclassify verbs.
- `ontology-engine`: a kind declares a storage class per attachment role.
- `attachment-projection`: projection reads only source bytes that match the manifest hash.
- `vault-layout`: `.gitattributes`/`.gitignore` describe the real attachment layout through a
  managed block; `.a2kay/trash/` is a retained, non-indexed, non-committed area.

## Impact

- Code: `services/files/attachments.py` becomes the file-storage side of the port;
  new `services/blob_store.py` (port + in-memory adapter), history and backup adapters under
  `services/files/`; `services/files/store.py` (`attach`, `remove`, `move`);
  `services/entity_store_memory.py` (uses the in-memory adapter); `core/attachments.py`
  (NFC, collision check); `core/schema.py` (`attachment_storage`); `core/layout.py`
  (managed blocks); `routers/entity.py` (`attachment_storage` param); `routers/admin.py`
  (`verify_attachments`, `reclassify_attachment`); `bootstrap/jobs/project_attachment.py`.
- Wire: one new optional argument on `entity.create`/`entity.update`; two new admin verbs.
  Manifest entries gain two keys; old entries without them still read.
- Depends on `server-owned-history` (the write scope and `History` port stage and commit the
  paths this change touches).
- Operator: history-class files above 1 MiB need `git-lfs` installed and GitHub LFS quota on the
  private remote.

## Order

Depends on `server-owned-history`; followed by `entity-is-fields-and-meta` (the vault migration, bead a2kay-e2l, runs between them). Binding implement/archive order: 1 `server-owned-history` → 2 `attachments-behind-a-blob-store` → vault migration → 3 `entity-is-fields-and-meta` → 4 `links-as-values` → 5 `error-catalogue` → 6 `mcp-wire-v2`.
