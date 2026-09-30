## 1. Shelf: git primitives in git-porcelain (co-develop per AGENTS.md §3)

- [x] 1.1 Resolve the shelf loop (`<shelf>/docs/agent-loop.md`); in `packages/git-porcelain` write failing tests for `commit_paths(repo, paths, message, trailers, author, committer, no_verify=True)`, `log_grep(repo, pattern, limit)`, `show_at(repo, rel, rev)`, plus `push(repo, refspec)`, `fetch(repo)`, `is_ancestor(repo, a, b)` — verify they fail
- [x] 1.2 Implement them; identity passed per call so an unset `user.name` still commits; `commit_paths` returns `None` on an empty commit — verify the package tests pass
- [x] 1.3 Consume through an uncommitted local path override while co-developing; `make check`'s `guard` step must refuse it if staged — verify `make guard` fails with the override, passes without
- [x] 1.4 Tag `git-porcelain-v0.2.0` in the shelf and pin it in `pyproject.toml` — verify `uv sync` resolves the tag and `make guard` passes

## 2. Trace id and principal before the verb

- [x] 2.1 Failing tests (`tests/services/test_audit_trace_context.py`): the trace id is readable inside the verb and equals the audit row's; principal is `cli` on CLI, `mcp:<client>` on MCP, `job:<name>` over the spoke; a nested audited call reuses the outer trace; `session_id` is recorded — verify red
- [x] 2.2 `ContextVar` for `(trace_id, principal, session_id, job_run)`; `@audited` mints and resolves before calling the verb; one principal resolver — verify 2.1 green
- [x] 2.3 Audit schema version 2: add `session_id` column, keep version-1 rows readable — verify `tests/services/test_audit_store.py` covers a v1 row read back
- [x] 2.4 Spawner mints a run id into the lease claims; resolver exposes it — verify a spoke-call test sees the run id
- [x] 2.5 Change events carry the trace id from the context — verify an entity-crud event test

## 3. History port and adapters

- [x] 3.1 Failing tests (`tests/services/test_history.py`) over a `tmp_path` git repo: `record` stages exact paths only, skips empty commits, writes trailers/author/committer, commits with no user identity, ignores a failing pre-commit hook — verify red
- [x] 3.2 `services/history.py`: `History` protocol (`record`, `record_all`, `log`, `read_at`, `dirty`, `degraded`), `GitHistory` over `git_porcelain`, `NullHistory` — verify 3.1 green
- [x] 3.3 Refuse-list tests: basename, case-insensitive; refused path unstaged, rest committed, `refused` alert raised — verify red then green
- [x] 3.4 Best-effort tests: held `index.lock` → verb succeeds, 3 retries, `degraded`, lock file untouched — verify red then green
- [x] 3.5 `log(uri)` via `log_grep '^A2kay-Entity: <uri>$'` across a move; `read_at` — verify tests pass
- [x] 3.6 Import contract: history adapter and push service contain no `subprocess` git call — verify the source-inspection test from vault-sync passes

## 4. One write scope

- [x] 4.1 Failing tests (`tests/core/test_write_scope.py`): one verb = one commit; nested scope commits once on outer exit; scope commits on exit after the body raised; memory store runs git never — verify red
- [x] 4.2 `core/write_scope.py`: guard + history + touched-path collector, `ContextVar` depth; `history.batch(label)` — verify 4.1 green
- [x] 4.3 `VaultEntityStore` and the attachment writer call `WriteScope.touched(...)` for every path they write, move (old and new) or remove; staging reads only the collector, never outcomes or `IndexSet` lists; `store.write()` enters it — verify the entity-crud suite and a `create`-with-attachment one-commit test
- [x] 4.4 Move adds `A2kay-Path`; every touched entity adds `A2kay-Entity` resolved through the file storage — verify the vault-layout "Sync and the graph name a file the same way" test
- [x] 4.5 Feedback, ontology persist/delete, validation baseline, distilled context writer enter the scope — verify one test per writer asserting a commit
- [x] 4.6 Delete `@serialized_write`; `routers/meta.py` and `routers/ontology.py` use the scope — verify `grep -r serialized_write src` is empty and tests pass
- [x] 4.7 Migration writer and link-name resync wrap their loops in `history.batch` — verify a three-entry manifest yields one commit and a failed entry 2 still commits entry 1

## 5. Deletion never forgets

- [x] 5.1 Failing test: `delete` of an entity with a tracked and a gitignored attachment → one commit removes note + tracked file; untracked bytes land in `.a2kay/trash/<type>/<id>/<stamp>/`; no orphan directory — verify red
- [x] 5.2 `remove()` handles the attachments directory — verify 5.1 green

## 6. Boot recovery, watcher batch, workspace sweep

- [x] 6.1 Failing test: a dirty tree at serve start becomes one "recovered: uncommitted changes found at startup" commit before the watcher starts; a clean tree makes none — verify red
- [x] 6.2 Boot recovery in `serve.py` lifespan before `serve_services` start — verify 6.1 green
- [x] 6.3 Failing test: an out-of-band edit → one "external edit" commit with `A2kay-Principal: fs`; a verb write is not recommitted — verify red
- [x] 6.4 Watcher commits each debounced burst through `record_all` inside the scope after reconcile — verify 6.3 green and the surface-reconciler tests
- [x] 6.5 Failing test: sweep commits a 4 KB untracked file, leaves a 20 MB one as `too_large`, refuses `.env`, stages a tracked large file — verify red
- [x] 6.6 Workspace sweep serve service: 24 h cadence, first-run when no stamp, stamp in the instance derived root — verify 6.5 green

## 7. Git bootstrap files

- [x] 7.1 Failing test: an existing `.gitignore` with `Assets/*` gains a managed region with `.*.tmp`, `*.conflict.*.md`, `.a2kay/trash/`; a fresh vault gets them too; no git command runs — verify red
- [x] 7.2 `core/layout.py` writes the region via the shelf `managed-region` package — verify 7.1 green

## 8. Push service, divergence, alerts

- [x] 8.1 Failing tests with a bare `tmp_path` remote: push ~30 s after last commit (clock injected), one in flight; fetch cadence; no pull/merge ever touches the tree; `history.remote: off` contacts nothing — verify red
- [x] 8.2 `services/history_push.py` serve service reading `A2KAY_HISTORY_REMOTE` (`auto` default) — verify 8.1 green
- [x] 8.3 Failing tests: classify `offline` (alert only after >24 h unpushed), `auth` (no retry, immediate alert), `diverged` (push to `a2kay/diverged/<instance>/<stamp>`, branch untouched); start on a clone with upstream ahead → `diverged` before first commit; startup push-access check — verify red then green
- [x] 8.4 History state and alerts on `admin.health` (`HealthResult.history`; drop `git_identity`) — verify a health test
- [x] 8.5 Menu-bar model shows a history line for open alerts; daemon glyph and state unchanged (`menubar/state_view.py`) — verify `tests/menubar` cases for `diverged`, `ok`, short `offline`

## 9. Operator CLI

- [x] 9.1 Failing tests: `a2kay admin history status` fields; `push` runs one attempt; `resolve` refuses while a server owns the vault, rebases and reconciles otherwise, stops on conflict; none on MCP/HTTP — verify red
- [x] 9.2 History verbs on the admin router (`surfaces=("cli",)`), work in the history service — verify 9.1 green and the layer-contract "Sync answers in the wire model" test

## 10. Remove sync

- [x] 10.1 Update the MCP surface test to the twelve tools and assert `sync` exists on no surface — verify red
- [x] 10.2 Delete `admin.synchronize`, `services/sync.py` (move `readiness` into history), `SyncResult`, `SyncNodeRef` and their tests — verify 10.1 green
- [x] 10.3 Remove `intro`'s sync section (`discovery.sync_section`, `SyncSection`, `Intro.sync`) and update intro tests and the L0 budget snapshot — verify discovery tests pass
- [x] 10.4 Delete `admin.install_precommit_hook`, `cli/precommit.py`, `PrecommitHookResult` and their tests — verify `grep -ri precommit src` is empty
- [x] 10.5 Delete `A2KAY_SYNC_MODE` handling; grep code, docs and `.env` examples — verify `grep -r A2KAY_SYNC_MODE` is empty outside `openspec/changes/archive`

## 11. Docs and ADR

- [x] 11.1 `docs/adr/0040-server-owned-history.md`: D1..D14 and the rejected alternatives — verify `codespell` passes
- [x] 11.2 `docs/design/philosophy.md`: layer 0 "files-canonical markdown + git" and the multi-device answer say the server commits every write and pushes; no folder sync — verify by reading the diff
- [x] 11.3 `docs/deploy.md`: SSH deploy key, `A2KAY_HISTORY_REMOTE`, first-boot recovery and sweep, `admin history` commands; out-of-band `git pull` only with the server stopped (`resolve`) — verify by reading the diff
- [x] 11.4 `core/layout.py` module doc and `docs/glossary.md` (write scope, history, external edit, workspace sweep, diverged ref) — verify the layer-contract documentation test
- [x] 11.5 At archive: rewrite the `vault-sync` and `discovery-handshake` Purpose lines in `openspec/specs/` (they still describe sync) — verify `openspec validate --specs --strict`

## 13. Amendment 2026-09-30: no trash, a server that syncs, the conflict lock (D10-D12, D18, D32-D36)

- [x] 13.1 Shelf `git-porcelain`: failing tests then `merge` (ff / merge commit / conflict with diff3 / blocked / hooks skipped) and `finish_merge` (waits for markers, stages edits and deletions) — verify shelf `make check`
- [x] 13.2 Failing test: `delete` leaves no note, no attachments folder and no trash copy on disk; the removal is one commit — verify red, then remove the trash from `remove()`, `TRASH_DIR` and the managed `.gitignore` region — verify green
- [x] 13.3 Failing tests (`tests/services/test_history_sync.py`): fast-forward on sync with nothing unpushed; merge commit with `A2kay-Principal: sync` when both moved; a pending hand edit is committed before the merge; `blocked` changes nothing; a rejected push syncs and pushes; merged paths are re-indexed — verify red
- [x] 13.4 Rename `services/history_push.py` to `services/history_sync.py`; `HistorySync` replaces `HistoryPusher`; drop the diverged-ref parking and `rebase_onto_upstream` — verify 13.3 green
- [x] 13.5 Failing tests: a conflict sets `conflict` and records the paths; every verb but `admin.health`/`history_status`/`instance_info`/`sync` refuses with the merge-conflict error; history commits nothing, the watcher does nothing and nothing is pushed while locked; the lock survives a restart; sync with a marker left changes nothing; sync after a hand fix commits, re-indexes, pushes and unlocks — verify red then green
- [x] 13.6 `admin sync` (CLI) and `a2kay sync`; with a server running it writes the sync request and waits for the status; `admin history_resolve` and `HistoryResolveResult` removed — verify a subprocess test against a running server's components
- [x] 13.7 Menu bar: "Sync now" item writes the request; history line for `conflict` and `blocked` — verify `tests/test_menubar_state_view.py`
- [x] 13.8 ADR 0040, `docs/deploy.md`, `docs/design/philosophy.md`, `docs/glossary.md` (drop `diverged`, add `sync`, `conflict lock`) — verify `codespell` and the layer-contract documentation test
- [x] 13.9 `openspec validate server-owned-history --strict` and `make check` green

## 12. Close

- [x] 12.1 `openspec validate server-owned-history --strict` passes
- [x] 12.2 `make check` green over the whole codebase
