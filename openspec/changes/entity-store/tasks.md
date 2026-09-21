## 1. The unit

- [x] 1.1 `core/entity.py` — frozen pydantic `Entity`: `type`, `id`, `uri`, `path`, `version`, `frontmatter`, `body`
- [x] 1.2 `title` and `ref` as properties, not fields
- [x] 1.3 `from_document(type_, doc)` kept; `to_document()` added
- [x] 1.4 `services/validation.py` imports it from `core`; its own definition is gone
- [x] 1.5 `core.uri.ref(type_, id_)` — canonicalizes on construction

## 2. The store

- [x] 2.1 `services/entity_store.py` — the `EntityStore` Protocol
- [x] 2.2 `VaultEntityStore` — absorbs `_path_for`, `_existing_path`, `_build_args`, `_load_template`, `_compose_document`, `_emit_companions`, `_relocate`, `_rewrite_declared_type`, `_mint_id`
- [x] 2.3 Attachments absorbed: `_attach`, `_select_attachment`, `_locate_attachment`, `_read_ingest_file`, `_stored_size`, `_bytes_or_refuse`
- [x] 2.4 `save` is a key-level patch (`set` / `unset` / `body`), merging inside the store
- [x] 2.5 `save` is idempotent: equal canonical version → no write, no refresh, `changed=False`
- [x] 2.6 The `if_version` precondition and its conflict sibling move inside
- [x] 2.7 `write()` async scope owning the lock; `WriteGuard`'s ADR-0029 docstring travels with it
- [x] 2.8 `_mint_id` asks the graph instead of walking the vault

## 3. The second adapter

- [x] 3.1 `MemoryEntityStore`
- [x] 3.2 One conformance suite, parametrized over both adapters
- [x] 3.3 An entity-verb test that touches no filesystem

## 4. The verbs

- [x] 4.1 `EntityRouter` holds an `EntityStore` and no vault root
- [x] 4.2 `create` / `update` / `delete` / `move` / `read` / `write_distilled` / `download` / `fetch_resource` migrated
- [x] 4.3 `async with store.write():` replaces `@serialized_write` on every entity verb
- [x] 4.4 `routers/meta.py` and `routers/admin.py` write through the store
- [x] 4.5 `services/enrichers` stops importing `frontmatter_io`
- [x] 4.6 `_entity_helpers.py` and `_entity_attachments.py` keep only what is still verb-level

## 5. The contract tightens

- [x] 5.1 `WriteResult.changed` on the wire; `tests/test_mcp_surface_invariant.py` updated deliberately
- [x] 5.2 `frontmatter_io` allowlist loses its six `a2kay-641.2` entries
- [x] 5.3 `body` refused as a frontmatter field name, with a test

## 6. Prove it

- [x] 6.1 Test: an unchanged write does not re-index and publishes no event
- [x] 6.2 Test: minting when a matching file exists but is not indexed
- [x] 6.3 Test: a comment on an untouched key survives a one-key write
- [x] 6.4 `docs/glossary.md` — `Entity`, `EntityStore`
- [x] 6.5 `AGENTS.md` §2 — each layer returns the abstraction built for its own consumers
- [x] 6.6 `openspec validate entity-store --strict`
- [x] 6.7 `make check` green, no carve-outs

> Applied 2026-09-21. `make check` green: 1431 passed, 2 skipped, 5 contracts kept, coverage 93%.
> Not yet archived — the change directory stays readable until the diff is reviewed.
>
> Three deviations from the design record, each with its reason in `design.md` or in the
> module docstring it affects:
> 1. **The store validates.** Splitting composition and validation around the verb put
>    the resolved path and pattern args back above the store between two calls.
> 2. **No `Entity.merged()`** — `yaml_merge.merge_into` merges in place, so a merge method
>    on a frozen model would mutate its own receiver. `to_document()` IS present: a
>    pass-through validator on `frontmatter` keeps ruamel's `CommentedMap` intact, so the
>    obvious write line is the correct one instead of a silent file-stripper.
> 3. **`MemoryEntityStore` derives no index.** The graph and search sidecars are built by
>    walking files; faking that would mean a second indexer that could disagree with the
>    real one. Tests needing backlinks, containment or `entity.list` still want a vault.
