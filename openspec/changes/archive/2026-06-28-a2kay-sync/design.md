## Context

a2kay should not be a git toolkit. Its one git need is a single correct sync action; agents should care about git only when a merge conflict needs a human/agent decision. Reuse:
- `AdminRouter.reconcile` content-hash-diffs the whole vault vs the graph index and (in-serve) emits ChangeEvents → triggers. It needs no git plumbing to know what changed, and it never touches git.
- The shared `WriteGuard` (single-writer) — the sync commit snapshot must hold it.
- `claude_code_cli` is the subprocess-discipline template (which/run/OSError/nonzero → typed error).
- During a conflicted merge git keeps three clean blobs in the index: stage 1 base, stage 2 **ours**, stage 3 **theirs** (`git show :N:path`) — markers only appear in the working-tree file.

## Goals / Non-Goals

**Goals:** one deliberate `synchronize` (commit→pull→reconcile→push) that handles everything correctly; conflicts surfaced as nodes the agent judges via ours/theirs; derived artifacts never synced; operability (no hangs, readiness check, failures surfaced).

**Non-Goals:** background cadence committer; commit/pull/push verbs; generic git tool; git hooks; git_init; branch management (single branch assumed); history/revert; auto-resolving conflicts.

## Decisions

**D1 — One composite `synchronize(*, message=None, dry_run=False)`, the only git surface.**
`full`: commit dirty (under the `WriteGuard`, with `message` or a default) → pull → resume/handle conflicts → reconcile → push. `pull-only`: pull → reconcile (never commit/push). `off`: no-op. Agents/operators invoke only this; never raw git.

**D2 — No cadence; a dirty-threshold hint drives it.**
There is NO background serve_service committing on a timer (it raced with writes and produced noisy history). Instead a deterministic **dirty hint** (count of changed objects ≥ a threshold, or "behind upstream") is surfaced in the `intro` sync element and as a lightweight note so the agent nudges the user to `synchronize` and supplies a meaningful `message`. Synchronization is always a deliberate act.

**D3 — Conflicts are judged by the agent via ours/theirs, never marker-parsed.**
On a pull conflict, do NOT abort and do NOT read the marker-corrupted working file. Read the authoritative unmerged set (`git diff --name-only --diff-filter=U`); for each entity path, extract the clean **ours** (`git show :2:path`) and **theirs** (`git show :3:path`) blobs and map the path to a node identity (kind/id/uri, via the reconciler's file→entity resolution). Raise `SyncConflictError` carrying `conflicted_nodes: [{kind,id,uri,ours,theirs}]` + `conflicted_files: [path]` (non-entity). It does NOT reconcile or push. The agent judges the two sides and writes the resolution with normal `entity.update` (clean content). On the next `synchronize`, paths whose markers are gone are staged + the merge commit completes, then reconcile + (full) push; still-conflicted paths are re-reported. **This works identically for body and frontmatter conflicts** — the corrupted file is never parsed; the agent always sees two clean versions and decides. Nothing auto-picks a side.

**D3a — `dry_run` preview, local-only.**
`dry_run=True` performs no git write and no network; returns the plan (would-commit nodes, ahead/behind from last fetch, paused-merge state). Pairs with the agent verb: preview → show user → run for real. (Fetch-backed conflict *prediction* is a follow-on.)

**D4 — Reconcile is separate and never commits.**
`synchronize` calls `reconcile` only after a successful pull/commit (nothing changed → no reconcile). Reconcile re-indexes + fires triggers; it performs no git operation. This is the clean split: synchronize owns git, reconcile owns catch-up.

**D5 — `sync_mode` ∈ {off, pull-only, full} via `A2KAY_SYNC_MODE`, default `off`.**
`off` no-op; `pull-only` pull+reconcile (replica, never commit/push); `full` the whole cycle (author). Env for v0.1.

**D6 — Push retry on non-fast-forward.**
After pushing, a non-ff rejection (a concurrent push landed) triggers re-pull (re-merge; conflicts re-enter D3) + re-push, bounded to ~2 attempts, then surfaces a `GitError`.

**D7 — Operability: never hang, always surface.**
All git invocations set `GIT_TERMINAL_PROMPT=0` (and SSH batch) so missing credentials fail loud instead of prompting/hanging. `commit` requires a committer identity (git config) — missing → a clear `GitError`. `sync.readiness(vault)` checks: is-repo, identity configured, remote configured, push access (`git ls-remote`); surfaced in `admin.health` + the `intro` sync element. Every git/auth/push failure is returned in the result/error so the agent surfaces it to the user. Credentials are a deployment concern: **a long-lived SSH deploy key (repo-scoped, revocable)** is recommended over a PAT (which can expire and silently break sync).

**D8 — Derived artifacts are gitignored.**
`layout`'s `.gitignore` excludes `*.distilled.md` (and any regenerated artifact). They are LLM-derived, non-deterministic, persist locally per instance, and regenerate on schedule/trigger — syncing them would cause perpetual conflict ping-pong. Sync carries only source of truth (entities, ontology, prompt, skills, jobs).

**D9 — Typed errors + subprocess discipline.**
`GitError` (infra: binary-missing / not-a-repo / nonzero-with-stderr / not-configured) and `SyncConflictError` (policy: per-node ours/theirs + manual files + hint), mirroring the claude-code-cli fail-loud pattern.

## Risks / Trade-offs

- **[Commit races a concurrent write] → Mitigation:** the commit snapshot holds the `WriteGuard` (D1), so it captures a quiescent tree; and sync is deliberate, not a background timer (D2).
- **[Frontmatter conflict blocks the node] → Mitigation:** SOLVED by D3 (ours/theirs, never parse the corrupted file) — the agent judges two clean versions and writes via `entity.update`. Non-entity conflicts remain manual-file (human shell).
- **[Agent-callable synchronize pushes in full mode] → Mitigation:** bounded to the user's own configured remote, opt-in `full` mode, dry-run available first; surfaced as an explicit property.
- **[Credentials expire / sync silently breaks] → Mitigation:** SSH deploy key over PAT (D7); readiness check + last-sync-error in health; `GIT_TERMINAL_PROMPT=0` so it never hangs.
- **[Push race] → Mitigation:** bounded pull-retry-push (D6).

## Migration Plan

Additive: a new service + one verb + typed errors + an intro/health element + a `.gitignore` line. No data/schema migration. Sync inert until `A2KAY_SYNC_MODE` is set. Rollback = remove the verb/service.

## Open Questions

- Dirty-threshold default for the hint (e.g. ≥5 changed objects) + whether to also nudge on "behind" (needs a fetch). Not blocking.
- `last-sync` outcome/timestamp persistence (outside the vault) for the health signal — include if cheap.
- Whether `pull-only` replicas should ever run regen jobs at all (they'd dirty the gitignored overlays locally — fine since ignored, but note).
