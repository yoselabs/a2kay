## 1. The wire layer

- [x] 1.1 `a2kay/wire/__init__.py` + `a2kay/wire/models.py` — `routers/responses.py` moves whole
- [x] 1.2 `EntitySummary` moves out of `routers/entity.py:64` into `a2kay/wire/models.py`
- [x] 1.3 Update every import site (6 routers, `services/sync.py`, `services/discovery.py`, `services/jobs/ctx.py`, tests)
- [x] 1.4 No re-export shim in `routers` — one home per model

## 2. Config home

- [x] 2.1 `core/config_home.py` — `default_config_root`, `legacy_config_root`, `migrate_legacy_config`
- [x] 2.2 `core/layout.py` and `services/ontology_store.py` import them from `core`
- [x] 2.3 `tests/test_config_migration.py` follows

## 3. Audit middleware

- [x] 3.1 `core/audit_middleware.py` → `services/audit_middleware.py`
- [x] 3.2 Update the 6 routers, `app.py`, `mcp_resources.py`, `routers/_base.py`, and 9 test sites

## 4. The contracts

- [x] 4.1 `layers` contract: app > routers > services > wire > core
- [x] 4.2 Name the three surviving edges in `ignore_imports`, each with its reason
- [x] 4.3 `forbidden` contract for `frontmatter_io` with the allowlist of today's importers
- [x] 4.4 Every allowlist entry carries the change number that will remove it

## 5. Truth in the docs

- [x] 5.1 `core/layout.py:16-18` — say what `services/sync.py` does, and name `A2KAY_SYNC_MODE`
- [x] 5.2 `core/layout.py:231` — same

## 6. Prove it

- [x] 6.1 `make archlint` green: 5 contracts kept, 0 broken
- [x] 6.2 Test: no `a2kay.core` module imports `a2kay.services` (the contract is the test)
- [x] 6.3 Test: the allowlist has no entry for a module that does not import `frontmatter_io`
- [x] 6.4 `openspec validate layer-contract --strict`
- [x] 6.5 `make check` green, no carve-outs

> Applied 2026-09-21. `make check` green: 1407 passed, 2 skipped, 5 contracts kept, coverage 93%.
> Not yet archived — the change directory stays readable until the diff is reviewed.
