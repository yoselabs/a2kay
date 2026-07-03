## 1. Sync service + typed errors (tests-first)

- [x] 1.1 Add `tests/services/test_sync.py` (REAL temp repos + bare remote): `run_git` fails loud (nonzero → `GitError` w/ stderr; not-a-repo → `GitError`) and sets `GIT_TERMINAL_PROMPT=0`; `sync_status` reports branch/clean/dirty/ahead/behind (zero w/o upstream, positive when behind); `current_mode` reads `A2KAY_SYNC_MODE` (default `off`); `readiness` reports repo/identity/remote/push-access without raising on a misconfigured vault. `synchronize(full, message)` commits+pulls+reconciles+pushes; `pull-only` never commits/pushes; `off` no-op; a clean up-to-date repo does NOT reconcile.
- [x] 1.2 Add `GitError(kind="infra")` + `SyncConflictError(kind="policy")` (carries `conflicted_nodes: [{kind,id,uri,ours,theirs}]`, `conflicted_files`, hint) to `core/typed_errors.py`.
- [x] 1.3 Add `src/a2kay/services/sync.py`: `run_git` (fail-loud, `GIT_TERMINAL_PROMPT=0`, `git -C`), `is_repo`, `current_mode`, `sync_status`, `readiness`, `unmerged_paths` (`diff --diff-filter=U`), `ours_theirs(vault, rel)` (`git show :2:`/`:3:`), `path_to_node(vault, schemas, graph, rel)` (reuse reconciler resolution), and `synchronize(vault, *, mode, schemas, graph, reconcile, commit, message=None, dry_run=False)` — orchestration per design D1/D3/D4/D6 (the caller passes a `commit` callable that holds the WriteGuard, and `reconcile`).

## 2. Conflict resolution: ours/theirs + resume (tests-first)

- [x] 2.1 Add `tests/services/test_sync_conflict.py` (repos engineered to conflict on a tracked entity, incl. a frontmatter conflict): a conflicting pull leaves the merge in progress, raises `SyncConflictError` with per-node `ours`/`theirs` (clean, parseable even when the merged file's frontmatter is corrupted) + node identity; non-entity conflict → `conflicted_files`; no reconcile/push. After the conflicted entity is rewritten clean (markers gone), a re-run stages + completes the merge, reconciles, pushes. Still-markered → re-report, no pull.
- [x] 2.2 Implement the conflict + resume branches in `synchronize`: detect in-progress merge; classify unmerged paths into nodes (with ours/theirs) vs files; on all-clean, `git add` + commit the merge then continue; never abort, never parse the corrupted file.

## 3. Push retry (tests-first)

- [x] 3.1 Add a test: a push rejected non-fast-forward (advance the bare remote out-of-band) triggers re-pull + re-push and succeeds; a persistent failure surfaces a `GitError` after the bounded retries.
- [x] 3.2 Implement bounded pull-retry-push in `synchronize` (re-pull re-enters the conflict path if the re-merge conflicts).

## 4. The synchronize verb + gitignore (tests-first)

- [x] 4.1 Add `tests/routers/test_admin_synchronize.py` (real repo+remote via AdminRouter `_setup`): `synchronize(message=...)` full cycle (a pulled entity appears in the graph after); the commit holds the `WriteGuard`; `off` no-op; `dry_run` reports the would-commit nodes and mutates nothing; a conflict raises `SyncConflictError`; assert the verb's surface (agent-exposed: `mcp` in expose). Add a layout test that `.gitignore` excludes `*.distilled.md`.
- [x] 4.2 Add `admin.synchronize(*, message=None, dry_run=False)` (`@a2kit.write()`, `@audited`) calling `sync.synchronize(..., schemas=self._ontology.schemas, graph=self._graph, reconcile=self.reconcile, commit=<guard-held commit>, ...)`; add to `tools`. Returns `SyncResult` (mode, dry_run, committed, pulled, pushed, reconcile summary, conflicted nodes/files, last_error?). Add `*.distilled.md` to `_GITIGNORE_CONTENT` in `core/layout.py`.

## 5. Sync-health in intro + health (tests-first)

- [x] 5.1 Add tests: `discovery.sync_section(layout)` reports branch/dirty/ahead/behind/conflict-paused/readiness/last-error + the dirty nudge above a threshold, marks a non-repo vault not-tracked without raising; `meta.intro` includes the `sync` element; `admin.health` carries the readiness fields.
- [x] 5.2 Add `SyncSection` to `responses.py`; `discovery.sync_section(layout)` (reuses `sync.sync_status`/`readiness`); wire into `IntroResult` + the assembler; add readiness fields to `health`.

## 6. Gate + decision sync

- [x] 6.1 Whole-codebase `make check` green per AGENTS.md §1 (ruff + format + ty + a2lint + pytest, no carve-outs).
- [x] 6.2 Update ADR 0017 + ADR 0025: git verbs superseded by one deliberate `synchronize` (commit→pull→reconcile→push, ours/theirs node conflict resolution, push retry, dry-run, `sync_mode`, no cadence, no hooks); derived artifacts gitignored; SSH-deploy-key credential guidance. Update the backlog entry.
