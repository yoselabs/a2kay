## Why

Architecture review candidate 2 ("the entity write use-case moves below the router")
turned out narrower than it looked: every store write is in `routers/entity.py`, and jobs
and migration call the verbs on purpose, for the same validation and audit trail. The real
defects are two admin verbs that write around the store (a2kay-foc), and kinds the engine
names that a vault may not have:

- `profile` exists only in the `k` pack. A fallback constant, a reconciler exception and an
  admin config-write branch exist only because it might be missing, and `intro` tells
  agents to create one where that fails.
- `inbox_file` (the drop-folder quarantine card) and `note`/`source` are used only by
  bundled jobs, which fail mid-run when their kind is missing.
- `migration/writer.py` is a client of the verbs filed under `services`, which is why the
  layer contract carries an exception for it.

ADR 0037 records the decisions.

## What Changes

- **Core kinds.** `profile` ships packaged, registers on every vault, and cannot be deleted
  (`core_kind`). The fallback, the reconciler exception and the config-write branch go.
- **Jobs declare kinds.** `__a2kay_job__["kinds"]`; a job whose kinds are missing is
  skipped by the scheduler and the dispatcher, refused by `run_job`, and reported by
  `validate_vault`. The bundled jobs declare theirs.
- **`inbox_file` → `dropped_file`**, at `Drops/{slug}.md`. The drop surfaces run only when the
  kind is registered and read its folder from the kind's pattern.
- **Admin writes go through the store.** `profile_set` and `resync_link_names` write inside
  the store's write scope (lock, validation, reindex) and publish a change event;
  `resync_link_names` skips markdown that is no entity and counts it. They call the store,
  not the audited `entity.update`, so `profile_set` keeps not logging the body.
- **One way to publish a change event**, shared by the entity router and admin.
- **`migration/writer.py` moves to `cli/`**; its layer-contract exception goes.

## Capabilities

### Modified Capabilities

- `ontology-engine`: core kinds.
- `job-runtime`: jobs declare kinds.
- `entity-crud`: admin writes publish change events.
- `attachment-inbox`: the quarantine kind is `dropped_file`, and its surfaces follow the kind.

## Impact

- Wire: `admin.list_jobs` gains `missing_kinds`; `ResyncNamesResult` gains `skipped_non_entity`.
  Additive.
- Vault: new vaults get `Drops/`; existing vaults migrate under a2kay-e2l.
