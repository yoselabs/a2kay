## 1. One way to publish a change event

- [x] 1.1 `core.events.publish_change`; `EntityRouter` and `admin.reconcile` use it

## 2. Core kinds

- [x] 2.1 Tests: a `pack="none"` vault has `profile`; `delete_type(profile)` is refused `core_kind`; a vault override wins; a vault without the template still composes the kernel body
- [x] 2.2 `bootstrap/core/` with `profile.yml` + template, moved from the `k` pack; `CORE_KINDS`
- [x] 2.3 `OntologyStore.load` merges core kinds; `delete` refuses them; install copies them
- [x] 2.4 `compose.load_template` falls back to the packaged core template
- [x] 2.5 `PROFILE_KERNEL_FALLBACK`, the reconciler kernel exception and `profile_kernel_path`'s fallback deleted

## 3. Admin writes through the store

- [x] 3.1 Tests: `profile_set` publishes `profile.updated`, reindexes, and still does not log the body; `resync_link_names` publishes per changed entity and counts `skipped_non_entity`
- [x] 3.2 `AdminRouter` takes the store and the bus; `profile_get`/`profile_set`/`resync_link_names` rewritten
- [x] 3.3 The `routers.admin -> core.frontmatter_io` allowlist line is re-justified or removed (closes a2kay-foc)

## 4. Jobs declare kinds

- [x] 4.1 Tests: a job with a missing kind is not scheduled, not dispatched, refused by `run_job`, listed with `missing_kinds`, and reported by `validate_vault`
- [x] 4.2 `JobMeta.kinds`, `missing_kinds`; scheduler, dispatcher, runner, `list_jobs`, `validate_vault`
- [x] 4.3 Bundled jobs declare their kinds

## 5. `dropped_file`

- [x] 5.1 Tests: adoption lands in `Drops/`; the nag surfaces are silent without the kind
- [x] 5.2 Kernel pack: `dropped_file.yml`, template, pack manifest, constitution text
- [x] 5.3 `core/inbox.py` → `services/files/dropped.py`, enumerating from the index; `INBOX_DIR` and `inbox_dir_path` deleted
- [x] 5.4 `adopt-inbox`, `graph.validate_vault`, `discovery` updated

## 6. The migration writer

- [x] 6.1 `services/migration/writer.py` → `cli/migration_writer.py`; the layer exception removed

## 7. Done

- [x] 7.1 Glossary: core kind, dropped_file; a2kay-e2l gains the `inbox_file` rename and job re-install
- [x] 7.2 `openspec validate core-kinds-and-admin-writes --strict`; `make check`
