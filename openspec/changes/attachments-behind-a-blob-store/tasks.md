## 0. Precondition

- [ ] 0.1 `server-owned-history` is archived (write scope, `History` port, exact-path staging); before archive: rebase the MODIFIED 'Git bootstrap files ship in the vault' (vault-layout) onto the text archived by server-owned-history (the delta already carries its `.*.tmp`/`*.conflict.*.md` entries and the history/`history.remote` paragraph; no `A2KAY_SYNC_MODE` or `admin.synchronize`) and verify `openspec validate attachments-behind-a-blob-store --strict` still passes

## 1. Tests first

- [ ] 1.1 Blob-store contract tests parametrized over every adapter — put returns size + sha256 + class, get round-trips, exists, move to trash, verify `ok/missing/mismatch/misclassified` (`tests/services/test_blob_store_contract.py`); verify they fail (no port yet)
- [ ] 1.2 Entity-attachment tests for the modified/added requirements: manifest carries `sha256` + `storage`; pre-change entry still downloads; class resolution order (override → kind role → `backup`); `invalid_attachment_storage`; NFC name; `attachment_name_collision`; identical re-attach writes nothing; replaced `backup` bytes land in trash (`tests/services/files/test_attachments_blob.py`); verify they fail
- [ ] 1.3 Git-backed tests over a throwaway repo under `tmp_path`: `backup` file never in any commit and `git check-ignore` reports it; small `history` file committed raw; >1 MiB `history` file committed as LFS pointer (skip with reason when `git-lfs` absent); LFS still applies after entity move; LFS missing → not committed, history degraded (`tests/services/files/test_blob_history.py`); verify they fail
- [ ] 1.4 Delete tests: attachment folder gone, `history` file readable at the delete commit's parent, `backup` bytes at `.a2kay/trash/<ts>/<rel>`, unrecorded file trashed, nothing unlinked (`tests/services/files/test_remove_attachments.py`); verify they fail
- [ ] 1.5 Ontology tests: `attachment_storage` round-trips, unmapped role resolves `backup`, `{source: cloud}` rejected by the meta-schema (`tests/core/test_schema_attachment_storage.py`); verify they fail
- [ ] 1.6 Layout tests: managed blocks written into an existing `.gitignore`/`.gitattributes` preserving outside lines (`Assets/*`, `Calls/`), idempotent byte-identical rewrite, no `raw/**`/`artifacts/**`, attachment folders marked binary, `.a2kay/trash/` ignored (`tests/core/test_layout_git_blocks.py`); verify they fail
- [ ] 1.7 Operator verb tests: `verify_attachments` reports each verdict plus `unrecorded`, writes nothing without `backfill`, backfill records `sha256`/`storage` in one commit; `reclassify_attachment` both directions, old versions kept on `history → backup`; kind change does not move existing bytes (`tests/routers/test_admin_attachments.py`); verify they fail
- [ ] 1.8 Projection test: LFS-pointer source fails `attachment_unverified` with managed region untouched; matching bytes project `done` (`tests/bootstrap/jobs/test_project_attachment_verified.py`); verify they fail

## 2. The port and the in-memory adapter

- [ ] 2.1 `services/blob_store.py`: `StorageClass`, `BlobKey`, `Stored`, `Verdict`, `Check`, `BlobStore` protocol, `MemoryBlobStore`; verify 1.1 passes for the memory adapter
- [ ] 2.2 `entity_store_memory.py` stores bytes through `MemoryBlobStore`, deleting its private bytes dict and upsert copy; verify the existing memory-store tests and 1.1 pass
- [ ] 2.3 Pin both entity-store backends to identical attachment results in `tests/services/test_entity_store_contract.py` (or the existing parity suite); verify it passes

## 3. The file adapter

- [ ] 3.1 `services/files/blobs.py` `FolderBlobStore`: atomic write into the entity's attachment folder, sha256, report touched path + class to the write scope; verify 1.1 passes for the file adapter
- [ ] 3.2 Backup half: `backup` paths reported untracked; `move_to_trash` moves to `.a2kay/trash/<UTC ts>/<vault-relative path>` (one timestamp per write scope), never unlinks; verify the `backup` cases of 1.2–1.4
- [ ] 3.3 History half, in the `GitHistory` adapter: stage `history` paths with `--force`; derive the `.gitattributes` LFS sub-section from touched manifests via `core/managed_region.replace_region` and stage it in the same commit; `LFS_THRESHOLD = 1 MiB`; startup `git lfs version` check → degraded `lfs_missing`, large path left unstaged; promote any new git primitive (force-add, `rm --cached`, lfs check) to the `git_porcelain` shelf package; verify 1.3 passes
- [ ] 3.4 `AttachmentStore` routes store/locate/read through the port; manifest entry `{name, media_type, size, sha256, role, storage}` as a pydantic model (declaration order is the key order); old entries read with `storage` = `backup`; verify 1.2 passes
- [ ] 3.5 `core/attachments.safe_attachment_name` NFC-normalizes; collision check by `casefold(NFC)` against the entity's entries → `attachment_name_collision`; verify the name cases of 1.2
- [ ] 3.6 Upsert: equal sha256 → no write; different bytes → trash a `backup` predecessor first; verify 1.2
- [ ] 3.7 `VaultEntityStore.remove` removes the attachment folder: `history` bytes deleted as reported removed paths, `backup` and unrecorded bytes trashed; `move` reports moved attachment paths so the LFS sub-section is rewritten; verify 1.3 (move) and 1.4 pass

## 4. Ontology and write surface

- [ ] 4.1 `core/schema.py` `EntityType.attachment_storage: dict[str, StorageClass]` + resolver (role → class, default `backup`); meta-schema accepts only `history|backup`; verify 1.5 passes
- [ ] 4.2 `routers/entity.py`: optional `attachment_storage` on `create`/`update`, invalid value → `invalid_attachment_storage`; class resolution override → kind → `backup`; verify the override cases of 1.2 and the MCP surface tests pass

## 5. Layout

- [ ] 5.1 `core/layout.py`: replace the fresh-vault-only `.gitignore`/`.gitattributes` constants with managed blocks (marker-delimited, `replace_region`) written on every install/start; `.gitignore` block adds `*.attachments/`, `attachments/`, `.a2kay/trash/`; `.gitattributes` block marks both attachment folder shapes binary and holds the LFS sub-section; verify 1.6 passes
- [ ] 5.2 Confirm `.a2kay/trash/` is outside every index and produces no change event through `core/vault_paths`; add a test if not already covered; verify the trash scenario passes

## 6. Operator verbs

- [ ] 6.1 `admin.verify_attachments(backfill=False)` + report model; non-zero CLI exit on any non-`ok`; `backfill` writes through the entity store in one write scope; verify 1.7 (verify cases) passes
- [ ] 6.2 `admin.reclassify_attachment(type, id, name, storage)`: `backup → history` force-stages (LFS if large); `history → backup` untracks via `rm --cached`, file kept; entry updated; one commit; verify 1.7 (reclassify cases) passes

## 7. Projection

- [ ] 7.1 `bootstrap/jobs/project_attachment.py` hashes the source when the entry has `sha256`; mismatch → `failed` / `attachment_unverified`, region untouched; verify 1.8 passes

## 8. Close

- [ ] 8.1 `docs/adr/0040-attachments-behind-a-blob-store.md` (Y-statement; D1–D6; rejected: all-in-git, all-out-of-git, content-addressed store outside the folder; amends ADR 0034's store-the-original clause with where); verify the file exists and `codespell` passes
- [ ] 8.2 `docs/glossary.md` gains `blob store`, `storage class`, `history class`, `backup class`, `trash`; `docs/design/primitive-shelf.md` updated if a local primitive was added; verify `make check` spell passes
- [ ] 8.3 `openspec validate attachments-behind-a-blob-store --strict` passes
- [ ] 8.4 `make check` green across the whole codebase
