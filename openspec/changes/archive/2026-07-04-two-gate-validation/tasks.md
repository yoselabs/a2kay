# Tasks — two-gate-validation

Tests-first (AGENTS.md §2). Whole-codebase `make check` green, no carve-outs (§1). Async verbs via `asyncio.run`, not pytest-asyncio.

## 1. Ratchet baseline (validation service)
- [x] 1.1 Write tests: a `.a2kay/validation-baseline.yml` mapping `path -> [checks]` loads to a lookup; `(path, check)` present → grandfathered, absent → new; missing file → everything new; load is read-only (file unchanged after evaluation).
- [x] 1.2 Implement baseline load + a `is_grandfathered(path, check)` / baseline set in `services/validation.py` (YAML via the existing yaml stack). No mutation on read.

## 2. Gate evaluation over dirty nodes (validation service)
- [x] 2.1 Write tests: given entity paths on disk (throwaway vault under `tmp_path`), the gate reads each file, runs `validate_entity`, returns only block-severity, non-baselined `(path, check)` violations; a warn-only node returns nothing; an out-of-band on-disk edit is seen (not a cached index).
- [x] 2.2 Implement the gate function/method (e.g. `ValidationService.gate(paths) -> list[GateViolation]`): read from disk via `frontmatter_io`, resolve kind, `validate_entity`, filter to block severity, subtract baseline. Define a small `GateViolation` type (`path`, `check`).

## 3. Sync-gate wiring (sync service)
- [x] 3.1 Write tests: `synchronize` in `full` mode with an injected gate that returns a new violation raises `SyncValidationError` and commits nothing (repo HEAD unchanged, tree still dirty); a gate returning `[]` commits as before; `off`/`pull-only` never call the gate; `dry_run` does not commit.
- [x] 3.2 Add `SyncValidationError` to `core/typed_errors.py`. Add a `gate: SyncGate | None = None` param to `sync.synchronize`; before the `full`-mode commit, if there are dirty entity nodes and a gate is present, call it and raise on any result. `sync.py` MUST NOT import `ValidationService`.

## 4. Admin wiring + operator verbs
- [x] 4.1 Write tests: `admin.synchronize` passes a gate built from its `ValidationService` (an out-of-band-broken node blocks the sync end-to-end); `admin.baseline_validation` writes the current block-violations to `.a2kay/validation-baseline.yml` and a following sync of those nodes is not blocked.
- [x] 4.2 Inject `ValidationService` into `AdminRouter.__init__` and wire it in `app.py`. Build the gate callback in `admin.synchronize` and pass it to `sync_svc.synchronize`. Add CLI-only `baseline_validation` (scan vault, write baseline) and `install_precommit_hook` (write `.git/hooks/pre-commit`). Both `surfaces=_CLI`.

## 5. Pre-commit hook
- [x] 5.1 Write a test: `install_precommit_hook` creates an executable `.git/hooks/pre-commit`; (smoke) the hook script references the a2kay gate entrypoint. Keep it POSIX `sh`.
- [x] 5.2 Implement `install_precommit_hook` + the small CLI entrypoint the hook calls (loads ontology + baseline, evaluates staged files, exits non-zero on a new violation). Do not write into `.git/` outside this explicit verb.

## 6. Integration + gate
- [x] 6.1 Confirm reads (`read`/`search`/`query`) never invoke the gate (add/point to a test); confirm save-time validation is unchanged.
- [x] 6.2 Run `make check` — full green, no carve-outs. Run `openspec validate two-gate-validation --strict`.
