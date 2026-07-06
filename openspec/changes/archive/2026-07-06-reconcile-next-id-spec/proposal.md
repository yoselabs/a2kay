# Reconcile the stale next_id spec

## Why

`lean-mcp-surface` removed the `entity.next_id` verb and folded its logic into
`entity.create` (auto-mint under the single-writer guard, no reservation, per
ADR 0032 folder-path identity). The removal is real and enforced — four tests
pin `next_id` off every surface (`test_mcp_surface_invariant.py`,
`test_cli_parity.py`, `test_entity_router.py`, `test_mcp_surface.py`), and
`mcp-surface` already declares it among the "removed verbs … SHALL NOT exist on
any surface."

But `surface-reconciler` still carries a live requirement — "next_id allocates
the next free id for a type" — describing `entity.next_id(type)` as if it exists.
This is the last baseline requirement naming a removed verb (found by the
requirement-header sweep during `retire-preprojection-attachment-model`, which
deliberately left it out to stay single-theme). It directly contradicts
`mcp-surface` and `entity-crud`.

## What Changes

- `surface-reconciler`: REMOVE the `next_id allocates the next free id for a type`
  requirement. Its live intent — the mint behavior (`max(existing numeric id) + 1`,
  vault-global, zero-padded to the placeholder width, minted under the write guard
  with no reservation) — is already fully specified in `entity-crud`'s "Create
  entity resolves file pattern from schema" requirement, which also states "There
  is no separate `next_id` verb" and carries the auto-mint + slug-only scenarios.
  So no coverage is lost.

Spec-only. No code change — the `next_id` verb is already gone.
