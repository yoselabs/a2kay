# vault-sync Specification

## MODIFIED Requirements

### Requirement: raw git access is confined to the git-porcelain package

All raw git invocation SHALL be confined to the substrate-neutral `git_porcelain` package, which shells
out to the git binary and returns clean data, and SHALL NOT depend on a2kay, a2kit, or a2effect. The
sync-policy module (`services/sync.py`) SHALL contain no direct `subprocess` git invocation — it
orchestrates the sync composite and the a2kay-domain concerns (conflict-as-node classification, the
sync-gate, mode policy) purely through the package's functions, and SHALL translate the package's
`GitError` into a2kay's typed `GitError` at the seam so the error dispatcher keeps its `kind` mapping.

#### Scenario: the sync-policy module invokes no git binary directly

- **WHEN** the sync-policy module's source is inspected
- **THEN** it contains no `subprocess` call to the git binary
- **AND** every git operation it performs is a call into the `git_porcelain` package

#### Scenario: the git-porcelain package carries no host coupling

- **WHEN** the `git_porcelain` package source is inspected
- **THEN** it imports no `a2kay`, `a2kit`, or `a2effect` module
- **AND** it raises its own `GitError`, which a2kay translates into its typed error at the seam
