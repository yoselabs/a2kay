# Tasks

## Dependency

- [x] Add `watchfiles` to `pyproject.toml` dependencies

## Code

- [x] `services/watcher.py`: `make_fs_watcher_service(components, *, debounce_ms)` — awatch the vault, filter to entity `.md`, run `admin.reconcile` per debounced burst, cancel cleanly
- [x] `app.py`: register it as the 2nd `serve_services` entry + import
- [x] Flip the "planned follow-up" notes in `docs/deploy.md` and `routers/entity.py`

## Tests

- [x] `tests/test_fs_watcher_e2e.py`: out-of-band on-disk edit → watcher → reconcile → `note.updated` on the bus (no manual reconcile); quiet vault publishes nothing + cancels clean
- [x] `tests/test_app.py`: serve_services now has two entries

## Verify

- [x] `openspec validate --strict fs-watcher` passes
- [x] `make check` green whole-tree (no carve-outs); the watcher e2e is stable
