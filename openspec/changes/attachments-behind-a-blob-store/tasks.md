## 0. Precondition

- [x] 0.1 `server-owned-history` and `init-only-vaults` are archived; the MODIFIED `vault-layout` and `vault-history` requirements are copied from the archived main text; verify `openspec validate attachments-behind-a-blob-store --strict` passes

## 1. Shelf: LFS primitives in `git-porcelain`

- [ ] 1.1 Tests first in the shelf package, over a throwaway repo and a `file://` bare remote with isolated git config: `lfs_available`, `lfs_setup` (local filter config, `required`, no hooks, `git lfs checkout` replaces pointers), `lfs_paths` (`check-attr filter`), `lfs_push` then `push` puts the bytes in a fresh clone, `lfs_fetch` before `merge` leaves no pointer, a missing remote object makes `lfs_fetch` raise `RemoteError`; skip with a reason when `git lfs version` fails; verify they fail
- [ ] 1.2 Implement; verify 1.1 passes and the shelf's own check is green
- [ ] 1.3 Tag `git-porcelain-v0.3.0`, push the tag, pin it in a2kay

## 2. Attachment rules (tests first)

- [ ] 2.1 `core/attachments`: `TEXT_EXTENSIONS`, `is_text_name` (case-insensitive), `looks_binary(head)` (NUL in the first 8 KiB), NFC in `safe_attachment_name`, `name_collision(existing, name)` by `casefold(NFC)` (`tests/core/test_attachments.py`); verify they fail, then pass
- [ ] 2.2 Tests for the shared rules through both stores: entry carries `sha256`; pre-hash entry downloads; NFC name; `attachment_name_collision`; `attachment_binary_as_text`; identical re-attach writes nothing (the file's mtime and the entity file are untouched); both stores return identical entries for the same input (`tests/services/test_attachment_rules.py`); verify they fail
- [ ] 2.3 `services/files/attachments.py`: `Attachment` gains `sha256`; `prepare`, `record`, `pick` shared by `services/files/store.py` and `services/entity_store_memory.py`; the memory store drops its own upsert and selection; verify 2.2 and the existing attachment tests pass

## 3. Layout

- [ ] 3.1 Tests: `.gitattributes` managed region written into an existing file keeping outside lines, byte-identical on re-run, no `raw/**`/`artifacts/**`; `git check-attr filter` gives `lfs` for `scan.png` and `deck.PPTX` in both folder shapes and unset for `data.CSV` (`tests/core/test_layout_git_attributes.py`); verify they fail
- [ ] 3.2 `core/layout.py`: the region generated from `TEXT_EXTENSIONS`, written by `a2kay init` only; `current_attributes_region(vault) -> bool` for the stale check; verify 3.1 passes

## 4. History and sync

- [ ] 4.1 Tests over a throwaway repo with a `file://` remote (`tests/services/test_history_lfs.py`): a verb-attached `scan.png` is committed as a pointer and `data.json` raw; a moved entity's binary stays a pointer; a hand-dropped 5 MB PDF in an attachment folder is swept as a pointer (no `too_large`); push puts the bytes in a fresh clone; sync from another clone brings bytes, not pointers; a missing remote LFS object skips the merge with the tree unchanged and no lock; `lfs_missing`: the attach verb is refused, the sweep reports `lfs_missing`; a stale `.gitattributes` is reported, not rewritten; a clone holding pointers gets bytes on start; verify they fail
- [ ] 4.2 `services/history.py`: `GitHistory.prepare_lfs()` at serve start via `lfs_setup`; health gains `lfs` and `attributes`; `record_dirty` and the sweep leave LFS paths out when LFS is missing and report them; the sweep's size cap skips LFS paths; verify the history cases of 4.1
- [ ] 4.3 `services/history_sync.py`: `lfs_fetch` between fetch and merge (a failure is a remote failure); `lfs_push` before `push`; one lock around remote operations; verify the sync cases of 4.1 and the existing sync tests
- [ ] 4.4 The entity store refuses a binary-named attach with `lfs_missing` (policy) when the vault is tracked and LFS is missing; wired in `app.py`; `lfs_missing` and `attachment_binary_as_text` added to the typed errors and preservation surface; verify 4.1

## 5. Operator verb

- [ ] 5.1 Tests: `verify_attachments` reports `ok`, `missing`, `mismatch` (a pointer file), `unhashed`, `binary_as_text`, `unrecorded` and the LFS byte total; writes nothing without `backfill`; `backfill` records `sha256` in one commit; CLI exits non-zero on a non-`ok` entry; read-only-verbs test covers it (`tests/routers/test_admin_verify_attachments.py`); verify they fail
- [ ] 5.2 `routers/admin.py` `verify_attachments(backfill=False)` + report model in `wire/models.py`; verify 5.1 passes

## 6. Projection

- [ ] 6.1 Test: a pointer-file source fails `attachment_unverified` with the region untouched; matching bytes project `done` (`tests/bootstrap/jobs/test_project_attachment_verified.py`); verify it fails
- [ ] 6.2 `bootstrap/jobs/project_attachment.py` hashes the source when the entry has `sha256`; verify 6.1 passes

## 7. Close

- [ ] 7.1 `docs/adr/0041-attachments-in-git-through-lfs.md` (D1–D6; rejected: keep split, trash, blob-store port, per-path LFS list, store outside the folder; amends ADR 0034's store-the-original clause)
- [ ] 7.2 `docs/deploy.md`: `git-lfs` required, LFS quota grows with every replaced version, resolving a conflicted binary with `git checkout --ours|--theirs`, re-run `a2kay init` to refresh `.gitattributes`, the history-rewrite option for existing raw binaries; `docs/glossary.md` gains `LFS`, `text-named`
- [ ] 7.3 Downstream changes drop the `keep` split: `error-catalogue` (no `invalid_attachment_keep`; add `attachment_binary_as_text`, `lfs_missing`), `mcp-wire-v2` (no `keep` in `attach`, no trash scenarios), `entity-is-fields-and-meta` (the entry is recorded by the attachment rules, not a blob store); verify each validates strictly
- [ ] 7.4 `openspec validate attachments-behind-a-blob-store --strict` passes
- [ ] 7.5 `make check` green across the whole codebase
