## REMOVED Requirements

### Requirement: a fixed-path context overlay write produces the discovery memory overlay through the core

**Reason**: Its only writer, the `intro-regen` job, is retired, and `intro` no longer reads the overlay (discovery-handshake: `map` replaces `memory`).
**Migration**: None. The entity-anchored `write_distilled` is unchanged.

### Requirement: the context overlay write is un-indexed and emits no change event

**Reason**: The write is deleted.
**Migration**: None.

### Requirement: the context overlay write is reachable from the job ctx

**Reason**: The write is deleted; `ctx.write_context_overlay` goes with it.
**Migration**: None. No other bundled job calls it.
