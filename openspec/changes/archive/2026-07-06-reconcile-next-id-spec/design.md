# Design

A single-requirement spec REMOVE. The only risk is losing coverage, so the
removal is gated on confirming the requirement's live intent is specified
elsewhere.

## Coverage confirmation

`surface-reconciler`'s "next_id allocates the next free id for a type" specifies
two things: (1) the existence of an `entity.next_id(type)` verb, and (2) the
mint algorithm (max numeric id + 1, zero-padded to width).

- (1) is false — the verb was removed by `lean-mcp-surface` and is pinned off
  every surface by test invariants. `mcp-surface` already carries the removal.
- (2) is fully specified in `entity-crud` "Create entity resolves file pattern
  from schema": *"When `id` is omitted and the type's `file_pattern` carries a
  numeric `{id}` or `{n}` placeholder, the system SHALL auto-mint the id as
  `max(existing numeric id for this type across the whole vault) + 1`
  (vault-global, never per-parent), formatted to the placeholder width, minted
  inside the single-writer guard so no reservation is required, and SHALL return
  the minted id … There is no separate `next_id` verb."* Plus the "Create without
  an id auto-mints and returns it" and "Slug-only type is not auto-minted"
  scenarios.

So removing the `surface-reconciler` requirement deletes a redundant,
contradictory leftover, not a unique spec. No MODIFY is needed anywhere.

## No code change

The `next_id` verb does not exist in the code (only a `_mint_id` helper
docstring references the old name, for provenance). Nothing to change beyond the
spec baseline.
