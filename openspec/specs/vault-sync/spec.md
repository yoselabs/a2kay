# vault-sync Specification

## Purpose
What stays true of the vault as a git repository now that the server owns its history (vault-history): derived overlays are never committed, git readiness is checkable and reported to the operator (never to the agent), and every git command goes through the one `git_porcelain` package. There is no agent-facing sync.

## Requirements

### Requirement: derived artifacts are not synced

The vault `.gitignore` SHALL exclude regenerated artifacts (`*.distilled.md`) so they are never
committed or pushed. These are LLM-derived, non-deterministic, and regenerated locally per
instance; committing them would churn history on every regeneration. No history staging path
(verb commit, watcher batch, boot recovery, workspace sweep) SHALL stage a derived artifact.

#### Scenario: distilled overlays are ignored by git

- **WHEN** a vault is made git-ready
- **THEN** its `.gitignore` excludes `*.distilled.md`

#### Scenario: writing an overlay makes no commit of it

- **WHEN** a distilled overlay is written for project "Acme Rollout"
- **THEN** no commit contains the overlay file

### Requirement: git readiness is checkable and surfaced

The system SHALL provide a git-readiness check reporting whether the vault is a repository, a
remote is configured, and push access is available. The result SHALL be surfaced via
`admin.health` and `a2kay admin history_status`, and SHALL NOT be surfaced on the agent-facing
`intro`. A missing committer identity SHALL NOT be reported as a readiness failure, because
the server supplies the identity per commit. A non-repo or unconfigured vault SHALL be
reported, not raised as an error from the check.

#### Scenario: readiness reports a misconfigured vault

- **GIVEN** a git repository with no remote configured
- **WHEN** the readiness check runs
- **THEN** it reports the remote as not configured
- **AND** does not raise

#### Scenario: readiness does not require a user identity

- **GIVEN** a git repository with no committer identity configured and a reachable remote
- **WHEN** the readiness check runs
- **THEN** it reports the vault as ready

### Requirement: raw git access is confined to one porcelain module

All raw git invocation SHALL be confined to the substrate-neutral `git_porcelain` package, which
shells out to the git binary and returns clean data, and SHALL NOT depend on a2kay, a2kit, or
a2effect. The history adapter and the push service SHALL contain no direct `subprocess` git
invocation — they orchestrate commits, trailers, staging policy, push, fetch and merge purely
through the package's functions, and SHALL translate the package's `GitError` into a2kay's typed
`GitError` at the seam so the error dispatcher keeps its `kind` mapping.

#### Scenario: the sync-policy module invokes no git binary directly

- **WHEN** the history adapter's and push service's sources are inspected
- **THEN** they contain no `subprocess` call to the git binary
- **AND** every git operation they perform is a call into the `git_porcelain` package

#### Scenario: the git-porcelain package carries no host coupling

- **WHEN** the `git_porcelain` package source is inspected
- **THEN** it imports no `a2kay`, `a2kit`, or `a2effect` module
- **AND** it raises its own `GitError`, which a2kay translates into its typed error at the seam
