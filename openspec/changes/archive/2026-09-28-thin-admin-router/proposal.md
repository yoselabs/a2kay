## Why

Architecture review candidate 8. The admin router did the work of several domains itself:
it walked the vault to seed the validation baseline, rewrote link display names, ran git
and wrote the pre-commit hook into `.git/`, copied the vault for export, and built a second
`FeedbackStore`. None of that could be called without the router. `SyncOutcome` copied the
wire `SyncResult` field for field; it existed because services could not import the wire
models, and that rule no longer holds (the stack puts `wire` below `services`).

## What Changes

- `ValidationService.seed_baseline(vault, path)` computes and writes the baseline.
- `services/link_names.py` holds the link-name resync; the router publishes the change events.
- `services/sync.install_precommit_hook(vault)` writes the hook.
- `services/files/export.copy_vault(layout, dest)` copies the vault.
- `app` passes its one `FeedbackStore` to the admin router.
- `SyncOutcome` is deleted; `sync.synchronize` returns `SyncResult`.
- Not moved: the job-history and trust store opens (one store call each), and the
  `graph.validate_vault` assembly (one caller; its checks already live in services).

## Capabilities

### Modified Capabilities

- `layer-contract`: operator work runs in services.

## Impact

No wire or behaviour change. The verb list, arguments and results are unchanged.
`admin.py` goes from 626 to about 520 lines.
