## MODIFIED Requirements

### Requirement: synchronize is one atomic composite, the only git surface

The system SHALL provide a single git-composite operation performing, in order: commit local changes (in `full` mode, under the single-writer guard, with the supplied message), pull, reconcile, and push (in `full` mode). On the MCP surface this operation SHALL be named `sync` (the canonical tool name); there SHALL be no standalone commit, pull, or push verb and no generic git tool; an agent or operator can invoke only this composite. Sync **status** (ahead/behind, clean, and mode) SHALL be surfaced through `intro`, not a separate status verb. It SHALL wrap git fail-loud (missing binary, not a repository, missing committer identity, or a nonzero git exit raises a typed git error carrying git's message) and SHALL set `GIT_TERMINAL_PROMPT=0` so missing credentials fail loudly instead of hanging.

#### Scenario: full sync commits, pulls, reconciles, and pushes

- **GIVEN** `sync_mode = full`, a repository with local changes, and a reachable remote
- **WHEN** `sync` runs with a message
- **THEN** local changes are committed with that message, pulled, reconciled, and pushed

#### Scenario: missing credentials fail loud, not hang

- **GIVEN** a remote that requires credentials the process does not have
- **WHEN** `sync` attempts a pull or push
- **THEN** it raises a typed git error rather than blocking on a prompt

#### Scenario: sync status is available through intro

- **GIVEN** a vault ahead of its remote by two commits
- **WHEN** `intro` is called
- **THEN** its output reports the sync status (ahead/behind, clean, mode) without a separate status verb
