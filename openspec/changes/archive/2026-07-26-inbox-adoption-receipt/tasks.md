Tests-first (AGENTS.md §2). One value threaded through the shared scan to the surface;
`make check` green at the end.

## 1. The receipt

- [x] 1.1 Test: `unlinked_inbox_files` reads `origin_path` from an adopted file's
      frontmatter, and tolerates its absence (older adoptions) as `None`.
- [x] 1.2 Test: the `intro` inbox section pairs each pending file with its `origin_path`,
      so the section cross-references the drop folder.
- [x] 1.3 Add `origin_path` to `UnlinkedInboxFile` + `unlinked_inbox_files`.
- [x] 1.4 Add `origin_path` to `InboxFileLine` and populate it in `inbox_section`.

## 2. Close out

- [x] 2.1 Update `docs/backlog.md`: the adoption-receipt gap is addressed for pending
      files; note the fuller all-status ledger verb as the remaining option.
- [x] 2.2 `make check` green, no carve-outs.
