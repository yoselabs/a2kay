## 1. Tests first

- [x] 1.1 Service-level tests for baseline seeding, link-name resync, vault copy, hook install and the sync result type (`tests/services/test_admin_work_in_services.py`)

## 2. Moves

- [x] 2.1 `ValidationService.seed_baseline`
- [x] 2.2 `services/link_names.py`
- [x] 2.3 `services/sync.install_precommit_hook`
- [x] 2.4 `services/files/export.copy_vault`
- [x] 2.5 `app` passes its `FeedbackStore` to `AdminRouter`
- [x] 2.6 Delete `SyncOutcome`; `synchronize` returns `SyncResult`

## 3. Close

- [x] 3.1 `docs/design/primitive-shelf.md` points at the new resync module
- [x] 3.2 `make check` green
