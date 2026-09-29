## 0. Precondition

- [ ] 0.1 `server-owned-history` is archived (write scope, `History` port, exact-path staging); before archive: rebase the MODIFIED 'Git bootstrap files ship in the vault' (vault-layout) onto the text archived by server-owned-history (the delta already carries its `.*.tmp`/`*.conflict.*.md` entries and the history/`history.remote` paragraph; no `A2KAY_SYNC_MODE` or `admin.synchronize`) and verify `openspec validate attachments-behind-a-blob-store --strict` still passes

## 1. Tests first

- [ ] 1.1 Blob-store contract tests parametrized over every adapter — put returns size + sha256 + `keep`, get round-trips, exists, move to trash, verify `ok/missing/mismatch/misclassified` (`tests/services/test_blob_store_contract.py`); verify they fail (no port yet)
- [ ] 1.2 Entity-attachment tests for the modified/added requirements: manifest carries `sha256` + `keep`; pre-change entry still downloads; `keep` resolution order (`attachment_keep` → kind role → file-type default: text `all_versions`, binary/audio/video `latest`); `invalid_attachment_keep`; dropped file follows the defaults (a `.vcf.gz` resolves `latest`); NFC name; `attachment_name_collision`; identical re-attach writes nothing; replaced `latest` bytes land in trash (`tests/services/files/test_attachments_blob.py`); verify they fail
- [ ] 1.3 Git-backed tests over a throwaway repo under `tmp_path`: `latest` file never in any commit and `git check-ignore` reports it; text `all_versions` file committed raw; binary `all_versions` file of any size (a 10 KB png too) committed as LFS pointer with a per-path `.gitattributes` line (skip with reason when `git-lfs` absent); LFS still applies after entity move; LFS missing → binary not committed, history degraded; a tracked raw binary becomes a pointer on its entity's next write (`tests/services/files/test_blob_history.py`); verify they fail
- [ ] 1.4 Delete tests: attachment folder gone, `all_versions` file readable at the delete commit's parent, `latest` bytes at `.a2kay/trash/<ts>/<rel>`, unrecorded file trashed, nothing unlinked (`tests/services/files/test_remove_attachments.py`); verify they fail
- [ ] 1.5 Ontology tests: `attachment_roles: {source: {keep: all_versions}}` round-trips, an undeclared role resolves to the file-type default, `keep: cloud` rejected by the meta-schema; `is_text` table (text/*, json, yaml, csv, markdown text; NUL in the head → binary; audio/video/pdf/zip binary) (`tests/core/test_schema_attachment_keep.py`); verify they fail
- [ ] 1.6 Layout tests: managed blocks written into an existing `.gitignore`/`.gitattributes` preserving outside lines (`Assets/*`, `Calls/`), idempotent byte-identical rewrite, no `raw/**`/`artifacts/**`, attachment folders marked binary, `.a2kay/trash/` ignored (`tests/core/test_layout_git_blocks.py`); verify they fail
- [ ] 1.7 Operator verb tests: `verify_attachments` reports each verdict plus `unrecorded`, writes nothing without `backfill`, backfill records `sha256`/`keep` in one commit and stages no bytes; `set_attachment_keep` both directions, old versions kept on `all_versions → latest`; kind change does not move existing bytes (`tests/routers/test_admin_attachments.py`); verify they fail
- [ ] 1.8 Projection test: LFS-pointer source fails `attachment_unverified` with managed region untouched; matching bytes project `done` (`tests/bootstrap/jobs/test_project_attachment_verified.py`); verify they fail

## 2. The port and the in-memory adapter

- [ ] 2.1 `services/blob_store.py`: `Keep`, `BlobKey`, `Stored`, `Verdict`, `Check`, `BlobStore` protocol, `MemoryBlobStore`; verify 1.1 passes for the memory adapter
- [ ] 2.2 `entity_store_memory.py` stores bytes through `MemoryBlobStore`, deleting its private bytes dict and upsert copy; verify the existing memory-store tests and 1.1 pass
- [ ] 2.3 Pin both entity-store backends to identical attachment results in `tests/services/test_entity_store_contract.py` (or the existing parity suite); verify it passes

## 3. The file adapter

- [ ] 3.1 `services/files/blobs.py` `FolderBlobStore`: atomic write into the entity's attachment folder, sha256, report touched path + `keep` to the write scope; verify 1.1 passes for the file adapter
- [ ] 3.2 `latest` half: `latest` paths reported untracked; `move_to_trash` moves to `.a2kay/trash/<UTC ts>/<vault-relative path>` (one timestamp per write scope), never unlinks; verify the `latest` cases of 1.2–1.4
- [ ] 3.3 `all_versions` half, in the `GitHistory` adapter: stage `all_versions` paths with `--force`; derive the `.gitattributes` LFS sub-section (one line per binary `all_versions` path, no size threshold, `is_text` on the working-tree head) from touched manifests via `core/managed_region.replace_region` and stage it plus every listed path in the same commit; startup `git lfs version` check → degraded `lfs_missing`, binary path left unstaged; promote any new git primitive (force-add, `rm --cached`, lfs check) to the `git_porcelain` shelf package; verify 1.3 passes
- [ ] 3.4 `AttachmentStore` routes store/locate/read through the port; manifest entry `{name, media_type, size, sha256, role, keep}` as a pydantic model (declaration order is the key order); old entries without `keep` read by the file-type default; verify 1.2 passes
- [ ] 3.5 `core/attachments.safe_attachment_name` NFC-normalizes; collision check by `casefold(NFC)` against the entity's entries → `attachment_name_collision`; verify the name cases of 1.2
- [ ] 3.6 Upsert: equal sha256 → no write; different bytes → trash a `latest` predecessor first; verify 1.2
- [ ] 3.7 `VaultEntityStore.remove` removes the attachment folder: `all_versions` bytes deleted as reported removed paths, `latest` and unrecorded bytes trashed; `move` reports moved attachment paths so the LFS sub-section is rewritten; verify 1.3 (move) and 1.4 pass

## 4. Ontology and write surface

- [ ] 4.1 `core/schema.py` `EntityType.attachment_roles: dict[str, AttachmentRole]` with `AttachmentRole.keep: Keep | None`; `core/attachments.is_text(media_type, head)` (design D3a); resolver role → `keep`, else file-type default; meta-schema accepts only `all_versions|latest`; verify 1.5 passes
- [ ] 4.2 `routers/entity.py`: optional `attachment_keep` on `create`/`update`, invalid value → `invalid_attachment_keep`; resolution `attachment_keep` → kind role → file-type default; verify the override cases of 1.2 and the MCP surface tests pass

## 5. Layout

- [ ] 5.1 `core/layout.py`: replace the fresh-vault-only `.gitignore`/`.gitattributes` constants with managed blocks (marker-delimited, `replace_region`) written on every install/start; `.gitignore` block adds `*.attachments/`, `attachments/`, `.a2kay/trash/`; `.gitattributes` block marks both attachment folder shapes binary and holds the LFS sub-section; verify 1.6 passes
- [ ] 5.2 Confirm `.a2kay/trash/` is outside every index and produces no change event through `core/vault_paths`; add a test if not already covered; verify the trash scenario passes

## 6. Operator verbs

- [ ] 6.1 `admin.verify_attachments(backfill=False)` + report model; non-zero CLI exit on any non-`ok`; `backfill` writes through the entity store in one write scope; verify 1.7 (verify cases) passes
- [ ] 6.2 `admin.set_attachment_keep(type, id, name, keep)`: `latest → all_versions` force-stages (LFS if binary); `all_versions → latest` untracks via `rm --cached`, file kept; entry updated; one commit; verify 1.7 (`set_attachment_keep` cases) passes
- [ ] 6.3 Set up the restic backup for `latest` bytes (design D11) on the owner's host: restic repository off the machine, daily job covering the vault's gitignored attachment folders and `Calls/`, credentials in the host's secret store (never in the vault or repo), documented restore in `docs/operations/`; verify one snapshot exists, restore it into a scratch copy and `a2kay admin verify_attachments` against that copy reports no `missing` for `latest` entries

## 7. Projection

- [ ] 7.1 `bootstrap/jobs/project_attachment.py` hashes the source when the entry has `sha256`; mismatch → `failed` / `attachment_unverified`, region untouched; verify 1.8 passes

## 8. Close

- [ ] 8.1 `docs/adr/0040-attachments-behind-a-blob-store.md` (Y-statement; D1–D6, D11; rejected: all-in-git, all-out-of-git, binaries in plain git below a threshold, mechanism-named settings, content-addressed store outside the folder; amends ADR 0034's store-the-original clause with how long); verify the file exists and `codespell` passes
- [ ] 8.2 `docs/glossary.md` gains `blob store`, `keep`, `all_versions`, `latest`, `trash`; `docs/design/primitive-shelf.md` updated if a local primitive was added; verify `make check` spell passes
- [ ] 8.3 `openspec validate attachments-behind-a-blob-store --strict` passes
- [ ] 8.4 `make check` green across the whole codebase
