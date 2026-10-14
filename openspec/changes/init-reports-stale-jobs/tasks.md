## 1. Tests first

- [x] 1.1 `tests/usecases/owner/make_a_folder_into_a_vault.feature` (`@bug:a2kay-fk9u`): a differing job copy is reported by `init` and `init --dry-run`, left alone, refreshed by `--refresh-jobs`, and the trust re-grant is named

## 2. Implementation

- [x] 2.1 `bootstrap/migrate.py`: the stale-jobs step; `app.init_vault(refresh_jobs=)`; `--refresh-jobs` in `__main__`
