## REMOVED Requirements

### Requirement: next_id allocates the next free id for a type

**Reason**: The `entity.next_id` verb was removed by `lean-mcp-surface` and its logic folded into `entity.create` (auto-mint under the single-writer guard, no reservation, ADR 0032). The verb is pinned off every surface by test invariants and already declared removed in `mcp-surface`. The mint behavior this requirement described (`max(existing numeric id) + 1`, vault-global, zero-padded to the placeholder width) is fully specified in `entity-crud`'s "Create entity resolves file pattern from schema" requirement — which also states "There is no separate `next_id` verb" and carries the auto-mint + slug-only scenarios — so no coverage is lost. This was the last baseline requirement still describing a removed verb.
