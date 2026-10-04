## 1. Tests first

- [x] 1.1 Every tool in `list_tools()` has a non-empty description
- [x] 1.2 No description names a tool as `router.verb`
- [x] 1.3 Unquoted dates, UTC and offset timestamps, and dates in a list are queryable as text
- [x] 1.4 Booleans and a bool default are stored as `true`/`false`
- [x] 1.5 A fixed-path placement's hint is the file
- [x] 1.6 `entity_read` lists a child that is contained in and mentions its parent once

## 2. Implementation

- [x] 2.1 Docstrings on `entity.read/create/update/delete/move` and `graph.validate_vault`
- [x] 2.2 Rewrite the `intro`, `search` and `graph_query` descriptions to MCP names
- [x] 2.3 `graph_indexer.prop_text` used for authored props and defaults
- [x] 2.4 `VaultPlacement.directory_hint` returns a placeholder-free pattern whole
- [x] 2.5 `EntityRouter.read` dedupes `backlinks`/`outgoing` by ref
- [x] 2.6 `make check` green; `openspec validate tool-descriptions-and-index-scalars --strict`
