## Why

The K vault migration is done: every K file the owner wanted is in the vault, the K-only work left
is a handful of files an agent moves by hand, and the work still open (the stranded `extra`
fields, duplicates, alias collisions, template bodies) reads only the vault. The migration code is
about 5,000 lines in `src` and 2,800 in tests that nothing at runtime imports, yet every change to
the store, the reader or the ontology has to keep it compiling and green. Old-format support
outside it — a config tree moved on every start, `.gitattributes` lines, a single `attachment:`
key, kinds with no `shape:`, DuckDB cleanup — serves files the owner's machine no longer has.

Decided with the owner on 2026-10-07 (grilling session):

- K stays a read-only archive. A later fix that needs K is made by hand or by an agent through the
  entity verbs.
- No backward compatibility and no second way to do one thing, where the second way exists only
  for old data. A format change rebuilds the derived stores; real upgrade scripts come later.
- `extra.k_source` stays on every migrated entity, for a final audit. `extra` keeps what the
  migration carried until a2kay-4865 maps it; it is not a place for new data.
- Kept, because they are current behaviour and not compatibility: plain link names without
  `[[ ]]`, jobs written as `run(ctx)` beside `run(ctx, args)`, the two page-cursor formats, and the
  `a2kay sync` / `a2kay doctor` commands (the documented commands; `admin sync` / `graph doctor`
  are the verbs under them).

## What Changes

- **BREAKING** (operator only): the `a2kay-migrate` command and every module under
  `services/migration/` and `cli/{migrate,migration_*,delta,convert_v2}.py` are deleted, with
  their tests.
- **BREAKING**: `create` no longer takes a `created` value; the entity store loses `restamp`.
- A file-stored kind must declare `shape:`; nothing infers it.
- Deleted: the a2kit config-home move, the owner's DuckDB/`audit.sqlite` cleanup, the
  pre-region `.gitattributes` lines, the single `attachment:` key, the unused list-column
  arguments of `list_`, and the `slugify` re-export from `services.bibliography`.
- `undeclared_field` no longer tells a writer to put data under `extra`.

## Capabilities

### Removed Capabilities

- `migration-delta`, `migration-manifest`, `migration-writer`, `ontology-v2-conversion`. Their spec folders are deleted
  outright: archive cannot write a capability with no requirements left.

### Modified Capabilities

- `entity-crud`: create stamps `created` itself; `restamp` removed.
- `ontology-engine`: `shape` required on file kinds.
- `layer-contract`: config home without the legacy move.
- `store-lifecycle`: the DuckDB cleanup removed.
- `validation-service`: the `undeclared_field` reason.

## Impact

- Code: `services/migration/`, `cli/{migrate,migration_*,delta,convert_v2}.py`,
  `services/entity_store*.py`, `services/files/store.py`, `routers/entity.py`, `mcp/server.py`,
  `core/{config_home,layout,schema,vault_placement,meta_schema}.py`, `services/derived_store.py`,
  `app.py`, `services/files/attachments.py`, `routers/_base.py` and its 10 callers,
  `services/bibliography.py`, `services/validation.py`, `pyproject.toml` (entry point,
  import-linter comment).
- Tests: `tests/services/migration/` deleted; `tests/test_config_migration.py` deleted;
  `tests/services/test_history_write_path.py` rewritten without the migration writer; every test
  building an `EntityType` from a `file_pattern` names its `shape`.
- Owner's machine: the `onboarding` instance's `audit.duckdb` is deleted by hand.
- Beads: a2kay-p0h0.45 and a2kay-p81 closed as not doing; a2kay-sau closed as done (all 384
  `Inbox/` files are captures); the vault-only items lose the word "lift".
