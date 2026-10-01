## 1. Tests first
- [x] 1.1 A definition with `required_relations` composes nothing and is reported
## 2. Build
- [x] 2.1 Remove `RelationSpec`, the two fields and every reader; tests build kinds with `children`/link fields
- [x] 2.2 Provenance from `extra` only; jobs read `node_uris` only
## 3. Done
- [x] 3.1 `openspec validate no-old-spellings --strict`; `make check`
