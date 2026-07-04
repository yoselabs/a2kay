# Tasks — lean-mcp-surface

Tests-first (AGENTS.md §2). Whole-codebase `make check` green, no carve-outs (§1). Async verbs via `asyncio.run`, not pytest-asyncio. Throwaway vaults under `tmp_path`; never touch the real vault.

## 1. `query` — the structured read (graph store + router)
- [ ] 1.1 Write tests: `query(kind=)` returns that kind's entities (parity with old `list_`); `query(parent=)` returns children (parity with `contains`); `query(backlinks_of=)` returns source entities (parity with `backlinks`); `query(outgoing_of=)` returns target entities (parity with `contained_in`/`outgoing`); `query(where={"title": "X"})` filters; `query(where={"secret": 1})` raises `unknown_filter_field`; pagination via `Page` cursor works. Port each folded verb's existing assertion to drive `query`.
- [ ] 1.2 Add `GraphStore.query_nodes(*, kind=None, parent_uri=None, backlinks_of=None, outgoing_of=None, where=None, limit, offset) -> list[Node]` compiling to PARAMETERIZED DuckDB (`?` binds only). Whitelist `where` keys to `{kind, id, title, path}`; unknown → raise. Combine filters with AND. Reuse the join shapes from `contains`/`backlinks`/`outgoing`.
- [ ] 1.3 Add the `query` verb to `routers/graph.py` (MCP, `@a2kit.read`), resolving `parent`/`backlinks_of`/`outgoing_of` entity refs (`kind/id`) to uris, returning `Page[EntitySummary]`.

## 2. `create` auto-mint + delete `next_id`/`exists`
- [ ] 2.1 Write tests: `create(kind="project", slug=..., no id)` mints `max+1` and the result reports the minted id; a second mint increments; a slug-only kind (`note`) is NOT minted and uses its slug; concurrent-safe (mint under the write guard); `exists` and `next_id` no longer exist on any router.
- [ ] 2.2 In `routers/entity.py`: fold `next_id`'s vault-global max+1 logic into `create` (trigger only when `id` absent AND the kind's `file_pattern` has a numeric `{id}`/`{n}` placeholder; format to width; mint inside `@serialized_write`). Expose the minted id on `CreateResult` (add an `id` field if not present). DELETE the `next_id` and `exists` methods and drop them from the `tools` tuple + any `NextIdResult`/`ExistsResult` responses no longer referenced.

## 3. `sync` canonical name + status into `intro`
- [ ] 3.1 Write tests: the MCP tool name for the git composite is `sync`; `intro` output includes sync status (ahead/behind, clean, mode).
- [ ] 3.2 In `routers/admin.py`: add `canonical_name_override="sync"` to the `synchronize` verb (mirror `search`'s pattern). In `routers/meta.py` `intro`: include sync status via `sync.sync_status`/`readiness` (read-only; no commit). Keep `synchronize` behavior unchanged.

## 4. Re-surface the demoted verbs (disposition)
- [ ] 4.1 Write/extend a test asserting the MCP-visible tool set across all routers is EXACTLY `{create, update, delete, move, read, search, query, validate_vault, sync, intro}` (the `mcp-surface` invariant), and that the named operator verbs are CLI-only.
- [ ] 4.2 Add `surfaces=_CLI` to: entity `list_`, `write_distilled`, `convert`, `upload`, `download`; graph `backlinks`, `broken_refs`, `contains`, `contained_in`, `walk`, `proposed_edges`; meta `suggest_profile`, `write_context_overlay`; ontology `list_kinds`, `describe`, `register`, `update`, `delete_kind`, `validate_kind`; admin `reconcile`. Leave their methods + behavior intact (internal callers, e.g. the reactive-reconcile spoke calling `reconcile` directly, must keep working). Define `_CLI` where a router lacks it.

## 5. Integration + gate
- [ ] 5.1 Confirm nothing internal broke: the reactive-reconcile spoke still fires (`reconcile` method callable), `convert`'s childless guard still uses `graph.contains` the method, search still works. Run the full suite.
- [ ] 5.2 Run `make check` — full green, no carve-outs. Run `openspec validate lean-mcp-surface --strict`.
