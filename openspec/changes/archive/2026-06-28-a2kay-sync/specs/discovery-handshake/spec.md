## ADDED Requirements

### Requirement: intro surfaces vault sync health and a dirty nudge

The `intro` manifest SHALL include a sync-health element reporting the vault's git state: branch, clean/dirty, ahead/behind (zero when no upstream), whether a merge is conflict-paused, git readiness (repo / identity / remote / push access), and the last sync error if any. When the number of uncommitted changed objects reaches a threshold it SHALL include a nudge to run `synchronize`. The element SHALL be deterministic and read-only (it runs `git status`-class reads, never a write or network mutation). A non-repo vault SHALL be marked as not git-tracked rather than raising.

#### Scenario: intro nudges when changes accumulate

- **GIVEN** a git-tracked vault with many uncommitted changed objects
- **WHEN** `intro` is called
- **THEN** its sync element reports the dirty state and a nudge to run `synchronize`

#### Scenario: intro reports a conflict-paused merge

- **GIVEN** a vault with an unresolved conflict from a prior sync
- **WHEN** `intro` is called
- **THEN** the sync element reports the merge as conflict-paused

#### Scenario: intro reports a non-repo vault without erroring

- **WHEN** `intro` is called in a vault that is not a git repository
- **THEN** the sync element marks the vault as not git-tracked
- **AND** the call does not raise
