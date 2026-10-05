## REMOVED Requirements

### Requirement: the intro-regen job distills the active-context overlay from recent activity

**Reason**: `intro`'s `memory` section, which the overlay fed, is replaced by `map`, computed from the graph on each call with no LLM (discovery-handshake). The job's input sample was the first entities by URI text, not the recent ones, so its brief was wrong by design.
**Migration**: None for agents: `intro().map` answers "what is new". Vaults keep their `.a2kay/context.distilled.md`; nothing reads it, and the owner may delete it.

### Requirement: the intro-regen job never mutates real entities

**Reason**: The job is deleted.
**Migration**: None.

### Requirement: the intro-regen job runs on a schedule with no trigger

**Reason**: The job is deleted.
**Migration**: None. A vault's installed copy of the job no longer finds its spoke call and fails its run; the owner deletes it.

### Requirement: the intro-regen job is bundled in the bootstrap pack

**Reason**: The job is deleted, so the bootstrap pack no longer installs it.
**Migration**: None.
