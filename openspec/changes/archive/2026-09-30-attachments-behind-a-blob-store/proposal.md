## Why

Attachments are the owner's original documents: DNA sequencing data, source PDFs, decks,
scans. Today the engine writes their bytes straight to disk and records no content hash. It
scaffolds a `.gitattributes` for a layout (`raw/**`, `artifacts/**`) that no longer exists,
so every binary it commits goes into git as ordinary content. The in-memory entity store
keeps its own copy of the attachment rules and skips the guards the file store applies.

The owner's rules (2026-09-30):
- everything in the vault is committed, with no "keep only the latest" class;
- text goes into git as ordinary content;
- binary bytes never enter the repository as ordinary git content, and go through git LFS at
  any size;
- bulk raw call audio moves out of the vault (bead a2kay-4v1).

`server-owned-history` already gives every write one commit and syncs with the remote.

## What Changes

- The attachment rules (name, media type, size cap, text check, hash, upsert, selection) are
  written once and called by both entity stores, which then apply the same guards and return
  the same results. The draft's blob-store port is dropped (design D3).
- The manifest entry gains `sha256`: `{name, media_type, size, sha256, role}`. Old entries
  without it still read.
- `.gitattributes` gains an a2kay-managed block:
  - every file in an attachment folder goes through LFS;
  - known text extensions are excepted and stay ordinary git content;
  - the dead `raw/**` and `artifacts/**` lines are gone.

  The patterns are static, so the block never changes on a write and two machines never
  conflict over it.
- A write whose name has a text extension but whose bytes are binary is refused
  (`attachment_binary_as_text`). This is the one way binary bytes could otherwise reach git
  raw.
- The server makes LFS work in the vault repository itself:
  - it writes the LFS filter into the repository's local git config, with
    `filter.lfs.required`, so a broken LFS fails the commit instead of storing raw bytes;
  - it downloads LFS objects before a merge and uploads them before a push;
  - when `git-lfs` is missing, a write that stores a binary is refused (`lfs_missing`), and
    the watcher and the sweep leave LFS paths uncommitted.
- Attachment names are NFC-normalized. A name that differs from an existing one only by case
  or Unicode normalization is refused.
- `a2kay admin verify_attachments` compares every manifest entry with the bytes. It reports
  missing bytes, a mismatch (including an LFS pointer standing in for the real file), an
  unhashed entry, and files nobody recorded. `--backfill` records the missing hashes.
- Projection refuses a source whose bytes do not match the manifest hash.
- ADR 0041 records the decision; the dead `raw/**` and `artifacts/**` lines go.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `entity-attachments`:
  - the manifest gains `sha256`;
  - bytes sit behind a blob store;
  - binaries go through LFS and text is ordinary git content;
  - names are normalized, and a binary under a text name is refused;
  - adds the verify verb.
  (The change keeps its name, although the blob-store port it was named after is dropped.)
- `attachment-projection`: projection reads only source bytes that match the manifest hash.
- `vault-layout`: `.gitattributes` describes the real attachment layout through a managed
  block.
- `vault-history`:
  - the server configures LFS in the vault repository and uploads LFS objects before pushing;
  - a missing `git-lfs` degrades history instead of committing binaries raw.

## Impact

- Code:
  - `services/files/attachments.py`: the shared attachment rules;
  - `services/files/store.py` and `services/entity_store_memory.py`: both use them;
  - `core/attachments.py`: NFC, collision check, text sniff;
  - `core/layout.py`: the `.gitattributes` managed block;
  - `services/history.py` and `services/history_sync.py`: LFS config, LFS-aware staging,
    LFS upload before push;
  - `routers/admin.py`: `verify_attachments`;
  - `bootstrap/jobs/project_attachment.py`.
- Shelf: `git-porcelain` gains the LFS primitives: configure, availability, push, and which
  paths the LFS filter owns.
- Wire:
  - one new admin verb;
  - manifest entries gain one key;
  - new error reasons: `attachment_name_collision`, `attachment_binary_as_text` and
    `lfs_missing`.
- Operator:
  - `git-lfs` must be installed wherever the server commits;
  - the GitHub remote needs LFS quota (approved);
  - existing vaults get the new `.gitattributes` block by re-running `a2kay init`.

## Order

Binding implement/archive order:
1. `server-owned-history` (archived).
2. `attachments-behind-a-blob-store`, this change.
3. The vault migration (bead a2kay-e2l).
4. `entity-is-fields-and-meta`.
5. `links-as-values`.
6. `error-catalogue`.
7. `mcp-wire-v2`.
