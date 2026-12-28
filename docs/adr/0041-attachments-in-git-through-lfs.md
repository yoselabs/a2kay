---
id: 0041
title: Attachments are committed; binaries through git LFS
statement: Every attachment is committed with its entity: text-named files as git content, all others through git LFS by static path patterns; a binary write is refused without LFS; names are NFC.
concerns: [attachments, history]
status: accepted
decided_by: Alex
updated: 2026-09-30
---

# 0041 — Attachments are committed; binaries through git LFS

## Decision

1. **Static patterns.** The `.gitattributes` region sends `**/*.attachments/**` and `**/attachments/**` through LFS and excepts the text extensions (`core/vault/attachments.TEXT_EXTENSIONS`, matched case-insensitively), leaving git's own diff, merge and line endings for them. No write changes the region; `a2kay init` writes it, the server reports it stale.
2. **Text by name, checked against the bytes.** A text-named file whose first 8 KiB hold a NUL is refused (`attachment_binary_as_text`): git would commit it raw.
3. **LFS in the vault's own config.** Before the first commit in a process, history writes `filter.lfs.*` with `required=true` into the repository's local config. No hooks are installed, so the sync uploads objects (`git lfs push`) before `git push`, and downloads them (`git lfs fetch`) before merging, so git's checkout never downloads. After a merge, `git lfs checkout` fills pointer files.
4. **Without LFS, nothing binary is committed.** A verb writing a binary attachment is refused (`lfs_missing`, policy); the watcher, the sweep and boot recovery leave LFS paths out and report them; the status carries the alert `lfs_missing`.
5. **One set of rules, two stores.** `services/files/attachments.prepare/record/choose` are called by the vault store and the in-memory store; the manifest entry is `{name, media_type, size, sha256, role}`. Identical bytes under the same entry write nothing.
6. **Verifiable.** `a2kay admin verify_attachments [--backfill]` reports `missing`, `mismatch` (an unfetched pointer too), `unhashed`, `binary_as_text`, `unrecorded`, and the bytes held in LFS; projection refuses a source that does not match its hash.

## Rejected

- **A `keep: all_versions | latest` split** with latest-only bytes outside git, a trash and a restic job (the first draft). The owner wants everything in history; the bulk audio leaves the vault instead.
- **A blob-store port.** Without the split, the folder adapter varied nothing; the shared part is domain rules, and a port beside the note writer would split one delete across two adapters.
- **A per-path LFS list derived from manifests.** It rewrote `.gitattributes` on every binary write, and two machines adding binaries would conflict over it — which locks the knowledge base.
- **A size threshold for LFS.** Binary bytes never belong in git as ordinary content.
- **`git lfs install` hooks.** Hooks are per clone and skipped by `--no-verify`; explicit calls cannot be skipped.
- **A content-addressed store outside the entity folder.** Obsidian embeds resolve against the note's folder.

## History

- 2026-09-30: decided (Alex, after dropping the keep split; one design review; OpenSpec change `attachments-behind-a-blob-store`).
- 2026-09-30: amends [[0034-attachment-ingestion-mode-matched-widget-first]], "always store the original": the original is always stored and committed, text as git content, binary through LFS.
- 2026-12-03: exception for the raw agent-session archive, which lives in object storage (ADR 0096); every other attachment stays as decided here.
