# vault-sync Specification

## ADDED Requirements

### Requirement: raw git access is confined to one porcelain module

All raw git invocation SHALL be confined to a single git-porcelain module (`services/git_porcelain.py`)
that shells out to the git binary and returns clean data. The sync-policy module (`services/sync.py`)
SHALL contain no direct `subprocess` git invocation — it orchestrates the sync composite and the
a2kay-domain concerns (conflict-as-node classification, the sync-gate, mode policy) purely through the
porcelain module's functions. This keeps git string handling out of the sync policy and the domain
mapping (path→node, schemas, graph) out of the porcelain.

#### Scenario: the sync-policy module invokes no git binary directly

- **WHEN** the sync-policy module's source is inspected
- **THEN** it contains no `subprocess` call to the git binary
- **AND** every git operation it performs is a call into the git-porcelain module

#### Scenario: the porcelain module carries no a2kay-domain coupling

- **WHEN** the git-porcelain module's source is inspected
- **THEN** it does not import a2kay's schema (`EntityType`), graph store, or validation types
- **AND** its functions take a vault path and git arguments, returning git data (never node identities)
