## 1. Tests first
- [x] 1.1 `id_written_twice`: a matching copy is reported; a disagreeing one says so; a frontmatter-only id is not
- [x] 1.2 `unplaced_file`: an unpadded folder and a letter-suffixed id are reported; a note with no `type:` is not

## 2. Build
- [x] 2.1 `ids_written_twice` replaces `id_mismatches`; check name, default severity, router
- [x] 2.2 `services/files/identity.unplaced`: indexable files declaring a file-stored kind that no pattern of it places; router
- [x] 2.3 Glossary, comments

## 3. Done
- [x] 3.1 `openspec validate layout-is-linted --strict`; `make check`
