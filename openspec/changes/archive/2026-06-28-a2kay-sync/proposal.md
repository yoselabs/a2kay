## Why

ADR 0017 made git the canonical sync layer but deferred the verbs; ADR 0025 made git the only out-of-band path. The right shape is **one deliberate action — `synchronize` — that does the whole git cycle correctly so agents never touch git plumbing**, except for the one thing only a human/agent can decide: merge conflicts. There is no background committer, no commit/pull/push verbs, no generic git tool. Conflicts surface as typed nodes the agent resolves by judging both sides. Derived artifacts (LLM-regenerated overlays) are never synced, so sync carries only source of truth.

## What Changes

- Add a single `synchronize(*, message=None, dry_run=False)` operation: **commit (with the message) → pull → reconcile → push**. The only git-touching surface; an agent or operator can invoke only this composite, never raw git.
- **No cadence / background committer.** Sync is a deliberate action. A **dirty-threshold hint** (e.g. "5 changed objects — run synchronize") surfaces in `intro` and tool responses so the agent nudges the user to sync. `synchronize` takes an optional commit `message`.
- **Reconcile after a successful sync only** (and standalone after manual edits). Reconcile catches the index/graph up and fires the jobs that should run; it **never commits**. The two are cleanly separate: synchronize = git; reconcile = catch-up.
- **Conflicts surface as nodes the agent judges.** On a pull conflict the merge is left in progress; for each conflicted entity, `synchronize` extracts git's clean **ours** and **theirs** versions (`git show :2:/:3:`) and reports them by node identity. The agent judges the two sides and writes the resolution via normal `entity.update` — works for body **and** frontmatter conflicts because the marker-corrupted file is never parsed. Non-entity conflicts are reported as manual files.
- **Push retries on a non-fast-forward rejection** (re-pull + re-push, bounded), then surfaces.
- **Operationally hardened:** `GIT_TERMINAL_PROMPT=0` (fail-loud, never hang), a committer identity requirement, and a startup/health **git-readiness check** (identity, remote, push access). Push/auth failures are surfaced to the agent → user.
- **Derived artifacts are gitignored** (`*.distilled.md`): LLM-regenerated, non-deterministic, persist locally per instance, never synced (prevents conflict ping-pong).
- `sync_mode: off | pull-only | full` (`A2KAY_SYNC_MODE`, default `off`): replica pulls, author does full. Single-branch assumption; no branch management.

## Capabilities

### New Capabilities
- `vault-sync`: the `synchronize` composite (commit→pull→reconcile→push) with ours/theirs node-level conflict resolution, push retry, dry-run, the `sync_mode` gate, the dirty-threshold hint, and a git-readiness health check.

### Modified Capabilities
- `discovery-handshake`: ADD a sync-health element to `intro` (branch/dirty/ahead/behind/conflict-paused/last-sync-error + the dirty-threshold nudge) so a cold agent sees drift and prompts the user.

## Impact

- `src/a2kay/services/sync.py` (new) — fail-loud `run_git` (with `GIT_TERMINAL_PROMPT=0`), `sync_status`, `is_repo`, `current_mode`, `readiness(vault)`, conflict ours/theirs extraction, node mapping, push-retry, and `synchronize(...)` orchestration.
- `src/a2kay/core/typed_errors.py` — `GitError` (infra) + `SyncConflictError` (policy, carries per-node ours/theirs + manual files).
- `src/a2kay/routers/admin.py` — one `synchronize` verb (reuses `self.reconcile`, holds the `WriteGuard` for the commit snapshot); git-readiness fields on `health`.
- `src/a2kay/services/discovery.py` + `routers/responses.py` — the `sync` element in `intro`.
- `src/a2kay/core/layout.py` — gitignore `*.distilled.md` (and any derived artifact).
- No cadence service, no git hooks, no commit/pull/push verbs, no generic git tool. Depends only on shipped pieces (reconciler, intro); git is the operator's authed binary (SSH deploy key recommended).
