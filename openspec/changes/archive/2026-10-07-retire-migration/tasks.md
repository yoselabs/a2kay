## 1. Delete the migration code

- [x] 1.1 Delete `src/a2kay/services/migration/`, `src/a2kay/cli/{migrate,migration_carry,migration_lift,migration_prep,migration_typed,migration_writer,delta,convert_v2}.py`, `tests/services/migration/`; drop the `a2kay-migrate` entry point and the "one-shot migrations" import-linter comment in `pyproject.toml`. Verify: `grep -rE "services\.migration|cli\.(migrat|delta|convert_v2)" src tests` is empty
- [x] 1.2 Rewrite `tests/services/test_history_write_path.py` to write through the entity store, not `write_manifest`. Verify: it still proves what it proved (one commit per batch)

## 2. Remove the migration hooks

- [x] 2.1 Tests first: create refuses a `created` value; no store has `restamp`. Verify: they fail before 2.2
- [x] 2.2 Remove `restamp` from `EntityStore`, `files/store.py`, `entity_store_memory.py` and `tests/test_content_homes.py`; remove the `created` seed from `EntityStore.create`, `routers/entity.py` and `_SPOKE_ONLY_PARAMS` in `mcp/server.py`. Verify: 2.1 passes

## 3. Remove old-format support

- [x] 3.1 `core/config_home.py` legacy move and its call in `core/layout.py`; delete `tests/test_config_migration.py`; add the "former tree left alone" test
- [x] 3.2 `services/derived_store.remove_leftovers` and its call in `app.py`; its test in `tests/test_cli_reads_beside_owner.py`
- [x] 3.3 `_LEGACY_GITATTRIBUTES` and the `drop=` path in `core/layout.py`
- [x] 3.4 The single `attachment:` key in `services/files/attachments.py`
- [x] 3.5 Shape: required for a file kind in `core/meta_schema.py`; `EntityType.shape` required when `file_pattern` is set; `effective_shape` and the inference fallback go (`infer_shape` stays only for the mismatch check). Every test building an `EntityType` names its `shape`. Verify: the refused-without-shape test fails before, passes after; the owner's ontology loads (`a2kay graph validate_vault`)
- [x] 3.6 `list_(*_fields)` in `routers/_base.py` and the column names at its 10 call sites
- [x] 3.7 The `slugify` re-export in `services/bibliography.py`
- [x] 3.8 `undeclared_field` reason in `services/validation.py` no longer names `extra`

## 4. Close

- [x] 4.1 `make check` green: 3230 passed
- [x] 4.2 Restart the owner's daemon; `a2kay graph validate_vault` on the owner's vault shows no new finding; a read works. Done: daemon restarted on this code; validate_vault 0 broken refs, 0 schema findings; project/155 reads (extra omitted). No create on the owner's vault, so nothing was written to it
- [x] 4.3 Beads: close a2kay-p0h0.45 and a2kay-p81 (not doing), a2kay-sau (done); retitle vault-only items without "lift"; update bd memory `k-source-is-provenance-only…` (the field stays, the writer is gone)
- [x] 4.4 Docs: `docs/glossary.md` and `AGENTS.md` mention no deleted module; tell the owner to delete `~/.config/a2kay/onboarding/audit.duckdb`
