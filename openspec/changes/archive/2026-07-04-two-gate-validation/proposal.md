# Two-gate validation

## Why

a2kay is edited two ways: **mediated** writes through `create`/`update` (which already validate on save, warn-default, block on severity), and **out-of-band** edits in Obsidian or an editor that never touch the app at all. Today only the first path is guarded. An out-of-band edit that breaks a required field, corrupts YAML frontmatter, or violates a schema flows straight into a `sync` commit and is pushed to the remote unchecked. There is no boundary that re-validates what actually lands in git.

Design decision **D8** makes validation two-layered and two-gated: **save-time** validation (the primary, mediated gate, already present) plus a **sync-gate** (the backstop for out-of-band edits) that runs at the commit boundary. The sync-gate **fails fast** — by explicit user decision it never commits with a *new* violation and there is **no force path** (data safety lives below the app: the vault is a git repo with Docker-volume backups, so a blocked commit threatens nothing). To make this adoptable on a real, already-messy vault, the gate is a **ratchet**: pre-existing "legacy drift" is baselined and grandfathered, only *new* violations block. Reads are never gated.

## What Changes

- **Sync-gate at the commit boundary**: `synchronize` validates the dirty entity nodes it is about to commit *before* committing. If any node has a **new** block-severity violation (one not in the ratchet baseline), the sync raises `SyncValidationError` and commits nothing. No `force`/bypass parameter exists.
- **Ratchet baseline in the vault**: a `.a2kay/validation-baseline.yml` file maps `relative/path.md → [check_name, …]` of accepted, pre-existing violations. It is git-versioned, travels with the vault, and is the *only* escape hatch — a human (or the seed command) edits it to accept drift; there is deliberately no runtime flag. A block-violation whose `(path, check)` is in the baseline is grandfathered; anything else is new and blocks.
- **`admin.baseline_validation` (CLI-only)**: scans the whole vault, computes every current block-violation, and writes them to the baseline. This is the "accept the current state of a messy vault" operation, and the way to re-tighten after fixing files.
- **Pre-commit hook (CLI-only `admin.install_precommit_hook`)**: installs a `.git/hooks/pre-commit` that runs the same gate over staged files, so an out-of-band `git commit` made outside `sync` is also caught locally.
- **Reads stay un-gated**: `read`/`search`/`query` never run the gate; a non-compliant node is always readable.

## Impact

- Affected specs: `validation-service` (ratchet baseline + gate evaluation), `vault-sync` (sync validates before commit, blocks new violations, no force; pre-commit hook).
- Affected code: `services/validation.py` (baseline load + gate evaluation over dirty nodes), `services/sync.py` (invoke an injected gate callback before commit; `SyncValidationError`), `routers/admin.py` (inject `ValidationService`; `baseline_validation` + `install_precommit_hook`; construct the gate callback for `synchronize`), `app.py` (wire `ValidationService` into `AdminRouter`), `core/typed_errors.py` (`SyncValidationError`).
- Save-time validation is already wired (`entity.create`/`update` → `_validate_or_raise`) and is unchanged. Depends on Change 2 (JSON Schema field validation already landed). No MCP surface change beyond `sync`'s existing tool; the seed + hook verbs are CLI-only operator acts.
