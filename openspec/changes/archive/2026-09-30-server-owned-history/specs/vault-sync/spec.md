## MODIFIED Requirements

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

## REMOVED Requirements

### Requirement: synchronize is one atomic composite, the only git surface

**Reason**: Every write is committed by the server (vault-history); there is no agent-facing git
operation. The `sync` tool and `admin.synchronize` are deleted.
**Migration**: Nothing to call. Pushing is automatic; operators use
`a2kay sync` and `a2kay admin history_status|history_push`.

### Requirement: synchronize always reconciles separately and never lets reconcile commit

**Reason**: The server's own sync re-indexes every path a merge changed (vault-history, "The
server syncs with the remote"); there is no agent-called composite to separate it from.
**Migration**: Nothing to call.

### Requirement: merge conflicts surface as nodes with ours/theirs, judged not auto-resolved

**Reason**: Agents never see a conflict: a merge conflict locks the knowledge base and every
verb refuses (vault-history, "A merge conflict locks the knowledge base").
**Migration**: The owner resolves the markers in the vault folder, by hand or with an AI that
has file access, and runs `a2kay sync`.

### Requirement: sync resumes the merge once conflicted nodes are clean

**Reason**: Resuming is the server's sync, not an agent verb.
**Migration**: `a2kay sync` finishes the merge once no conflicted file holds a marker.

### Requirement: push retries on a non-fast-forward rejection

**Reason**: Re-pulling on rejection merged into the working tree at runtime.
**Migration**: A rejected push syncs and pushes again inside the server (vault-history, "The
server syncs with the remote").

### Requirement: a dry-run previews the sync without mutating

**Reason**: No sync verb remains to preview.
**Migration**: `a2kay admin history_status` reports dirty paths, unpushed commits and the state.

### Requirement: sync_mode gates the operation

**Reason**: `A2KAY_SYNC_MODE` and pull-only are deleted; commits always happen.
**Migration**: One setting, `history.remote: auto|off` (environment `A2KAY_HISTORY_REMOTE`),
decides only whether the server pushes and fetches.

### Requirement: sync validates staged nodes before commit and blocks new violations

**Reason**: The file is truth and the commit is best-effort; the write path is the gate. Blocking
a commit would leave a written file out of history.
**Migration**: Block-severity checks still run on every verb write; `validate_vault` reports the
rest.

### Requirement: A pre-commit hook can enforce the gate on out-of-band commits

**Reason**: Server commits skip client-side hooks and out-of-band edits are committed by the
watcher; the hook would only block recovery.
**Migration**: `admin.install_precommit_hook` is deleted. Operators remove an installed
`.git/hooks/pre-commit` by hand if they installed one.
