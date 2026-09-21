## 1. The rules, stated once

- [x] 1.1 `core/vault_paths.py` — `is_derived`, `is_config`, `is_archived`, `is_indexable`, `derived_sibling`
- [x] 1.2 `graph_indexer._iter_md_files` consults it (three inline rules gone)
- [x] 1.3 `reconciler.scan` consults it
- [x] 1.4 `watcher._is_entity_md` consults it — name-shaped rules only, since its path is absolute
- [x] 1.5 `routers/entity.write_distilled` and `core/layout.context_distilled_path` use `DERIVED_SUFFIX`

## 2. Locations come from the ontology

- [x] 2.1 `declared_path(schemas, type_, id_)` in `services/ontology_store.py`
- [x] 2.2 `profile_kernel_path()` + `PROFILE_KERNEL_FALLBACK` — the one spelling
- [x] 2.3 `inbox_dir_path()` over `core.inbox.INBOX_DIR` — likewise one spelling
- [x] 2.4 `admin.profile_get` / `profile_set` resolve it
- [x] 2.5 `reconciler`'s orphan exemption resolves it
- [x] 2.6 `discovery.user_section` / `profile_suggestion` resolve it; `UserSection.source` reports the resolved name
- [x] 2.7 `bootstrap/jobs/adopt_inbox` takes the resolved inbox directory

## 3. Prove it

- [x] 3.1 Tests for the three rules, against names and no vault
- [x] 3.2 Test: moving `profile`'s `file_pattern` moves every reader
- [x] 3.3 Test: a `kernel`-pack vault falls back, once
- [x] 3.4 Test: no module outside the two owners spells a declared location (executable source, not docstrings)
- [x] 3.5 `openspec validate declared-locations --strict`
- [x] 3.6 `make check` green, no carve-outs
