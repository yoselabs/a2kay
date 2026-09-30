## Why

Any a2kay command turns the folder it runs in into a vault. `build_components` scaffolds
`.a2kay/`, installs a pack and rewrites `.gitignore` for every CLI verb, `serve` and
migration, so `a2kay admin --help` in the a2kay repository edited that repository's
`.gitignore`, and `serve` in the wrong folder would start committing to that folder's git.
Separately, a verb marked read can still write: nothing checks the mark, so a read on the
CLI or the HTTP API can change the vault.

Owner decisions 2026-09-29/30 (bead a2kay-06d, items 1 and 2):

1. Only `a2kay init` creates a vault. Every other command refuses in a folder that is not
   one.
2. Read verbs never change anything in the vault, on every surface.

## What Changes

- **New: `a2kay init [--pack kernel|k|none]`.** Writes `.a2kay/` (config tree, pack,
  `pack.yml`), the managed `.gitignore` region and `.gitattributes`. Idempotent: on a vault
  it fills what is missing and refreshes the managed region, touching nothing the owner
  wrote. Runs no git command.
- **BREAKING: every other vault command refuses outside a vault.** A vault is a folder with
  `.a2kay/pack.yml`. `serve`, every verb, `a2kay sync` and migration exit with "not a
  knowledge base: run `a2kay init` here first" and write nothing. A cloned vault carries
  `pack.yml`, so it needs no init.
- **Startup writes nothing into the vault.** `build_components` only opens an existing vault;
  the managed `.gitignore` region is refreshed by `a2kay init`, not on every start.
- **New: a read verb that tries to write fails.** A read verb entering the write scope raises
  a `bug`-kind error and writes nothing, whichever surface called it.
- **Docker:** the image's `serve` refuses an empty `/vault` until `a2kay init` has run in the
  volume. Starting from a clone automatically is bead a2kay-fef.

## Capabilities

### New Capabilities

- `read-only-verbs`: a verb marked read changes nothing in the vault.

### Modified Capabilities

- `vault-layout`: the vault is created by `a2kay init` only; commands refuse outside a vault;
  the `.gitignore`/`.gitattributes` files are written by init.

## Impact

- Code: `app.py` (`init_vault` split out of `build_components`), `core/layout.py`
  (`is_vault`), `core/typed_errors.py` (`NotAVaultError`), `__main__.py` (`init`),
  `cli/verbs.py`, `cli/migrate.py`, `serve.py`, `core/call_context.py` (read flag),
  `services/audit_middleware.py`, `core/write_scope.py`, `routers/_base.py`.
- Tests: every test that built components on a fresh folder initializes it first.
- Docs: `docs/deploy.md` (init before first serve, Docker volume), README quickstart.

## Order

After `server-owned-history` (archived). Before `attachments-behind-a-blob-store`.
