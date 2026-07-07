# vault-sync Specification

## Purpose
Cross-device vault sync over git, exposed as a single atomic `synchronize` composite (commit, pull, reconcile, push) gated by `sync_mode`. Merge conflicts surface as nodes with git's clean ours/theirs versions for the agent to judge and resolve via the normal entity update path; derived overlays are never synced; readiness is checkable and surfaced in health and intro.
## Requirements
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

### Requirement: synchronize always reconciles separately and never lets reconcile commit

After a successful pull or commit (and only then — a no-op sync does not reconcile), `synchronize` SHALL run the reconciler so the index reflects the working tree. Reconcile SHALL perform no git operation. Change detection SHALL be the reconciler's content-hash diff. In serve the reconcile emits change events so triggers fire; standalone it re-indexes without firing triggers.

#### Scenario: reconcile catches up after a pull

- **GIVEN** a remote with new commits touching tracked entities
- **WHEN** `synchronize` pulls them
- **THEN** the graph index reflects the pulled entities afterward

#### Scenario: a no-op sync does not reconcile

- **GIVEN** a clean repository already up to date with its remote
- **WHEN** `synchronize` runs
- **THEN** it makes no commit, pull, or push and does not reconcile

### Requirement: merge conflicts surface as nodes with ours/theirs, judged not auto-resolved

When a pull conflicts, `synchronize` SHALL NOT abort and SHALL NOT parse the marker-corrupted working file. For each unmerged entity path it SHALL extract git's clean ours and theirs versions and map the path to a node identity, raising a conflict error carrying, per node, its identity and both versions; non-entity conflicts SHALL be listed separately as manual files. It SHALL NOT reconcile or push while unresolved. Resolution SHALL be by the agent judging the two versions and writing the result via the normal entity update verb (no new verb, no direct file access), which works for both body and frontmatter conflicts.

#### Scenario: a conflict is reported as a node with both versions

- **GIVEN** local and upstream changes that conflict on a tracked entity
- **WHEN** `synchronize` pulls
- **THEN** it raises a conflict error listing the entity by node identity with its ours and theirs versions
- **AND** it does not reconcile, push, or auto-pick a side

#### Scenario: a frontmatter conflict is still reported with clean versions

- **GIVEN** a conflict that corrupts an entity's frontmatter
- **WHEN** `synchronize` pulls
- **THEN** the node is still reported with parseable ours and theirs versions (the corrupted merged file is not parsed)

#### Scenario: a non-entity conflict is a manual file

- **GIVEN** a conflict on a path that is not a registered entity
- **WHEN** `synchronize` pulls
- **THEN** that path is reported among manual files, not as a node

### Requirement: sync resumes the merge once conflicted nodes are clean

While a merge is unresolved, `synchronize` SHALL re-report the still-conflicted nodes without pulling again. When the previously-unmerged entity paths no longer contain conflict markers, it SHALL stage them, complete the merge commit, reconcile, and (in `full` mode) push.

#### Scenario: resolving the nodes lets the next sync complete

- **GIVEN** a paused merge whose conflicted entities were resolved via entity update
- **WHEN** `synchronize` runs again
- **THEN** it completes the merge commit, reconciles, and (in `full`) pushes

#### Scenario: an unresolved conflict keeps sync paused

- **GIVEN** a paused merge with conflict markers still present
- **WHEN** `synchronize` runs again
- **THEN** it re-reports the still-conflicted nodes and does not pull, reconcile, or push

### Requirement: push retries on a non-fast-forward rejection

When a push is rejected as non-fast-forward (a concurrent push landed), `synchronize` SHALL re-pull and re-push a bounded number of times before surfacing a typed git error.

#### Scenario: a concurrent push is absorbed by a retry

- **GIVEN** a push rejected because the remote advanced
- **WHEN** `synchronize` handles the rejection
- **THEN** it re-pulls and re-pushes
- **AND** surfaces an error only if it still cannot fast-forward

### Requirement: a dry-run previews the sync without mutating

`synchronize` with dry-run set SHALL perform no git write and no network and SHALL return a plan: the nodes that would be committed, ahead/behind, and any paused-merge state. The working tree and remote SHALL be unchanged. Dry-run is safe on any surface.

#### Scenario: dry-run reports the plan and changes nothing

- **GIVEN** `sync_mode = full` and uncommitted entity changes
- **WHEN** `synchronize` runs with dry-run
- **THEN** it reports the would-commit nodes and ahead/behind and makes no commit, pull, or push

### Requirement: sync_mode gates the operation

The system SHALL read a `sync_mode` of `off`, `pull-only`, or `full` (default `off`). `off` makes `synchronize` a no-op; `pull-only` pulls and reconciles but never commits or pushes; `full` does the whole cycle.

#### Scenario: pull-only never pushes

- **GIVEN** `sync_mode = pull-only` and local changes
- **WHEN** `synchronize` runs
- **THEN** it pulls and reconciles and does not commit or push

### Requirement: derived artifacts are not synced

The vault `.gitignore` SHALL exclude regenerated artifacts (`*.distilled.md`) so they are never committed or synced. These are LLM-derived, non-deterministic, and regenerated locally per instance; syncing them would cause perpetual merge churn.

#### Scenario: distilled overlays are ignored by git

- **WHEN** a vault is made git-ready
- **THEN** its `.gitignore` excludes `*.distilled.md`

### Requirement: git readiness is checkable and surfaced

The system SHALL provide a git-readiness check reporting whether the vault is a repository, a committer identity is configured, a remote is configured, and push access is available. The result SHALL be surfaced via `admin.health` and the `intro` sync element. A non-repo or unconfigured vault SHALL be reported, not raised as an error from the check.

#### Scenario: readiness reports a misconfigured vault

- **GIVEN** a git repository with no committer identity configured
- **WHEN** the readiness check runs
- **THEN** it reports identity as not configured
- **AND** does not raise

### Requirement: sync validates staged nodes before commit and blocks new violations

The system SHALL, in `full` mode before committing, run the validation gate over the dirty entity nodes it is about to commit. If any node has a **new** block-severity violation (one not grandfathered by the ratchet baseline), `synchronize` SHALL raise a typed `SyncValidationError` listing the offending `(path, check)` pairs and SHALL commit nothing, leaving the working tree untouched. There SHALL be **no** force, bypass, or `--no-verify` parameter on `synchronize` for the gate; the only way to accept a violation is to fix the node or edit the baseline. A sync with no new violations proceeds to commit, pull, reconcile, and push unchanged. The gate SHALL NOT run in `off` or `pull-only` modes (they never commit), and reads are never gated.

#### Scenario: Out-of-band edit with a new violation blocks the commit

- **GIVEN** `sync_mode = full` and a node edited out-of-band into a block-severity violation not in the baseline
- **WHEN** `synchronize` runs
- **THEN** it raises `SyncValidationError` naming that node and check
- **AND** nothing is committed or pushed

#### Scenario: A grandfathered violation does not block

- **GIVEN** `sync_mode = full` and a dirty node whose only block-severity violation is listed in `.a2kay/validation-baseline.yml`
- **WHEN** `synchronize` runs
- **THEN** the gate reports no new violations and the commit proceeds

#### Scenario: No force path exists

- **GIVEN** a sync blocked by a new violation
- **WHEN** the operator looks for a bypass
- **THEN** `synchronize` exposes no force/bypass parameter for the gate; the node must be fixed or the baseline edited

### Requirement: A pre-commit hook can enforce the gate on out-of-band commits

The system SHALL provide a CLI-only `admin.install_precommit_hook` operation that installs a `.git/hooks/pre-commit` hook running the validation gate over the staged files and exiting non-zero on a new block-severity violation, so a `git commit` made outside `synchronize` is also caught locally. The hook SHALL be installed only by this explicit operator action; a2kay SHALL NOT write into `.git/` implicitly.

#### Scenario: Installed hook rejects a staged new violation

- **GIVEN** the pre-commit hook is installed
- **AND** a file staged with a new block-severity violation
- **WHEN** `git commit` runs
- **THEN** the hook exits non-zero and the commit is aborted

### Requirement: raw git access is confined to one porcelain module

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

