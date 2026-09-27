## 1. Tests
- [x] 1.1 Lifecycle: delete, namesake, namesake removed, alias added and removed — each equals a rebuild and leaves nothing dangling
- [x] 1.2 Two spellings → two rows, one backlink; `[[085]]`/`[[85]]` → one row; scoped fields bind different kinds; binding never changes how a link was written; broken = unbound wikilink
- [x] 1.3 Upsert identity; migration drops and recreates the edge table

## 2. Implementation
- [x] 2.1 `core.uri.resolution_key`, `node_keys`
- [x] 2.2 Edge model, DDL, v15 migration
- [x] 2.3 `upsert_node`/`delete_node` unbind; `resolve` on `node_key`; scoped `bind_all_pending`
- [x] 2.4 Emission by origin and key; `link_scopes`; distinct backlinks, walk, node queries, mention clusters

## 3. Docs
- [x] 3.1 ADR 0039; glossary
- [x] 3.2 `openspec validate edge-lifecycle --strict`; `make check`
