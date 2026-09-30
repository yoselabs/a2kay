## Context

See proposal.md for why. State of the code at 7add8c4:

- No auto-commit. Entity writes only write files. The only commit path is `admin.synchronize`
  (MCP tool `sync`, `src/a2kay/routers/admin.py:227-260` → `src/a2kay/services/sync.py:173`):
  `add -A`, validation gate (`sync.py:259`), commit, `pull --no-rebase`, push with retry.
  Default mode `off` (`sync.py:97-99`, `A2KAY_SYNC_MODE`). A merge conflict leaves markers in
  canonical files and is handed to the agent to fix via `entity_update`, which reads the
  markered file and can fail with an untyped YAML error.
- Vault writers, all under the vault root: `VaultEntityStore` (`services/files/store.py`:
  create/save/move/remove/write_overlay/attach/companions/type rewrite/projection mark),
  attachment bytes (`services/files/attachments.py`), `FeedbackStore.write`
  (`services/feedback_store.py`, `.a2kay/feedback/`), `OntologyStore._persist/delete`
  (`services/ontology_store.py`), `validation.write_baseline`, `documents.write_document`
  (`.a2kay/context.distilled.md`), `core/version.py:73-81` (`.conflict.*.md` siblings),
  bootstrap/layout scaffolding, migration manifest (`cli/migrate.py`).
- Locking has two spellings: `store.write()` (`routers/entity.py:171` and others) and
  `@serialized_write` (`core/write_guard.py:67`, used at `routers/meta.py:154,178`).
  Ontology writes take neither (`routers/ontology.py`). `WriteGuard` is a non-reentrant
  `asyncio.Lock` (`core/write_guard.py:39-63`).
- Audit: `AuditEntry.trace_id` is a field default (`services/audit_store.py:66`), so it is
  minted in the decorator's `finally`, after the verb returned
  (`services/audit_middleware.py:170-181`). Principal is the MCP session id
  (`audit_middleware.py:49-66`), `None` for spoke and CLI. The spoke lease subject is already
  `job:<name>` (`services/jobs/spawner.py:55`).
- `git_porcelain` (shelf, `git-porcelain-v0.1.0`, `pyproject.toml:147`) offers only `run_git`,
  `is_repo`, `dirty_rels`, `sync_status`, `show_stage`, `readiness`; `run_git` is a blocking
  subprocess.
- `admin.install_precommit_hook` (`routers/admin.py:283-294`, `cli/precommit.py`) runs the
  validation gate on every commit.
- `remove()` unlinks only the `.md`; the `*.attachments/` directory is left behind
  (`services/files/store.py:252-257`).
- The generated `.gitattributes` names `raw/**`, `artifacts/**` — a layout that no longer
  exists (`core/layout.py:52-56`). `.gitignore` is written only when absent
  (`core/layout.py:250-252`).
- The watcher debounces at 1600 ms and classifies `.md` entities and `.a2kay/ontology/*.yml`
  (`services/watcher.py:47-66`); it is one of three serve services (`serve.py:148`).
- The menu bar model knows only daemon states (`menubar/state_view.py:14-22`).
- Every save bumps `updated`; ruamel re-indents lists on first touch (a one-time diff).
- Job write patterns: `adopt_inbox` one create per file; `project_attachment` one update per
  entity minutes later; `extract_shared_sources` one create per entity; resync and migration
  are loops of N saves.
- Real vault: 57 GB on disk, 52 GB of it `Calls/` audio/video (already gitignored). Pack
  682 MiB, ~1600 commits. Largest tracked blobs 54 MB pptx, 22 MB pdf, 6 MB genome VCF.
  ~550 modified and ~3150 untracked files (scratch, html caches, json). `Assets/*` is
  gitignored by the owner as a blob store. Remote auth is HTTPS + macOS keychain, which a
  launchd daemon with a locked keychain cannot use. Credentials were committed, pushed, and
  purged with `git filter-repo` on 2026-09-28.

## Goals / Non-Goals

**Goals:**

- Every change to the vault is in history without anyone asking, attributable to an entity, a
  principal and a trace.
- Nothing the server does can put a secret into history or lose a deleted entity.
- Remote backup that a daemon can do alone and that never rewrites the working tree.

**Non-Goals:**

- History as MCP tools (log, restore, at-date). Trailers make them possible; `entity-restore`
  comes later with an `A2kay-Restored-From` trailer.
- Attachment `keep` (`all_versions`/`latest`), LFS and `.gitattributes` repair — `attachments-behind-a-blob-store`
  (D-A1..D-A4), next in order.
- Multi-writer merging. One server owns one vault; divergence is an operator event.
- A purge verb. Purging history stays a manual `git filter-repo` act.

## Decisions

Owner-approved decisions (D-H1..D-H14) are captured as D1..D14. D15 onward fill details the
owner left open; each carries its reason.

- **D1 — one write scope (D-H1).** `WriteScope` = guard + history + touched-path collector,
  in `core/write_scope.py`. It is the only critical section; every vault writer enters it:
  entity store, attachments, feedback, ontology, baseline, distilled context, migration,
  watcher batch. `@serialized_write` is deleted and `store.write()` becomes the scope's
  entry. Nesting uses a `ContextVar` depth per task, so a nested entry does not re-acquire the
  non-reentrant lock; the outermost exit commits. The memory store uses the same scope with
  `NullHistory`.
- **D2 — history port (D-H2).** `services/history.py`: `History` protocol with
  `record(change) -> CommitId | None` (exact paths, label, trailers), `record_all(label,
  trailers)` (watcher and boot recovery), `log(uri, limit)`, `read_at(rel, rev)`, `dirty()`,
  `degraded()`. Adapters `GitHistory` and `NullHistory`, wired once in `app.py`. The file
  storage receives the scope, never a git handle. New git primitives `commit_paths`,
  `log_grep`, `show_at` are promoted to the `git_porcelain` shelf package.
- **D3 — one commit per outermost scope; no time window (D-H3).** Jobs do not write one
  entity in a loop; a window would add pending state, a shutdown flush, one commit with many
  trace ids, and would merge the very step "restore previous version" wants to undo.
  Batching exists where it helps: the watcher's debounced "external edit" batch, and
  `history.batch(label)` around migration and resync loops.
- **D4 — exact staging (D-H4).** The file storage reports every path it writes, moves
  (old and new) or removes to the write scope's collector (`WriteScope.touched(...)`) at the
  moment it does so; a verb commit stages exactly what the collector holds. Staging never
  reads store outcomes or `IndexSet` lists — outcomes stop carrying paths in
  `entity-is-fields-and-meta`, and the collector is the one source either way. Never
  `add -A` on the verb path. The watcher batch stages indexable paths and `.a2kay/`. A daily workspace commit
  stages everything else under 1 MiB not on the refuse-list and reports what it refused.
- **D5 — refuse-list (D-H5).** Staging never adds `.env*`, `.envrc`, `*secret*`, `*token*`,
  `credentials*`, `*.pem`, `*.key`, `id_rsa*`; a refused path raises an operator alert. The
  generated `.gitignore` also ignores `.*.tmp` and `*.conflict.*.md`.
- **D6 — trailers (D-H6).** `A2kay-Entity: kay://entity/<type>/<id>` (one per touched entity),
  `A2kay-Principal: <mcp:client | job:name | cli | fs>`, `A2kay-Trace`; a move adds
  `A2kay-Path: old -> new`; job runs add `A2kay-Job-Run`. Author = principal, committer =
  `a2kay`, both passed with `-c`/env so an unset git user never blocks a commit.
- **D7 — trace id before the verb (D-H7).** `@audited` mints `trace_id` and resolves the
  principal before calling the verb and publishes both in a `ContextVar`; the audit row,
  commit trailers and change events read the same value. One resolver: lease principal on
  the spoke, MCP client name on MCP, `cli` otherwise.
- **D8 — file is truth, commit is best-effort (D-H8).** A commit failure never fails the verb.
  Retry 3x with backoff, then log and set `degraded`; the tree stays dirty. On boot, before
  the watcher starts, a dirty tree becomes one commit "recovered: uncommitted changes found at
  startup". Never delete a stale `index.lock`. Commits run via `asyncio.to_thread` while the
  scope is held. Skip empty commits. Server commits use `--no-verify`; the pre-commit hook
  feature is deleted — the write path is the gate.
- **D9 — the watcher does not recognize self-writes (D-H9).** A verb commits before the
  watcher's debounce fires, so the tree is clean. A server write still dirty when the batch
  runs is committed as "external edit" — a mislabel, not a loss.
- **D10 — deletion is a commit (D-H10, amended 2026-09-30).** `remove()` deletes the note and
  its attachments directory from disk and commits the removal; earlier commits and the remote
  keep the content. No trash folder, no purge verb. (First build moved them to
  `.a2kay/trash/`; the owner dropped it: git is the recovery tool, and anything outside git
  will be committed too once attachments go through the blob store.)
- **D11 — the server syncs with the remote (D-H11, amended 2026-09-30).** A serve service
  pushes ~30 s after the last commit (one in flight) and syncs at start and every ~10 min:
  fetch; when the remote is ahead, merge it in (fast-forward when nothing local is unpushed,
  a merge commit when both moved); re-index what arrived; push. A rejected push syncs and
  pushes again. `offline` → backoff, alert only after >24 h unpushed; `auth` → non-retryable
  alert. Alerts are history states in the menu-bar model. Recommend an SSH deploy key over
  keychain HTTPS. (First build never pulled and parked a diverged `HEAD` on
  `a2kay/diverged/<instance>/<stamp>`; two machines then never converged without an operator.)
- **D12 — `a2kay sync` and the menu bar's "Sync now" (D-H12, amended 2026-09-30).** Both run
  one sync immediately and report the result. Neither is on the MCP or HTTP surface; agents
  never see git. `admin history_status` and `admin history_push` stay; `admin history_resolve`
  (a rebase with the server stopped) is removed. The ours/theirs-as-nodes flow stays deleted;
  its full replacement is parked in bead a2kay-8tp.
- **D13 — sync leaves every surface (D-H13).** `sync` leaves MCP and HTTP; `A2KAY_SYNC_MODE`
  and pull-only are deleted; one setting `history.remote: auto|off`. `intro`'s sync block is
  removed.
- **D14 — future restore and at-date (D-H14).** `git log --grep '^A2kay-Entity: <uri>$'` finds
  every version across renames. A DuckDB `revision(uri, commit, path, op, at)` cache may come
  later, always rebuildable from git. "At date" means commit time.

Details chosen here:

- **D15 — `history.remote` is the environment variable `A2KAY_HISTORY_REMOTE`, default
  `auto`.** Every a2kay setting is an environment variable today and no vault config file
  exists; a file for one key would be a second config home.
- **D16 — `auto` means: push when the current branch has an upstream on a remote; otherwise
  commit locally and report `no remote`.** A vault with no remote is a valid setup, not an
  error.
- **D17 — the scope commits on exit even when the body raised.** Files already written are
  truth (D8); a migration that fails at entry 2 commits entry 1, which keeps the
  migration-writer's resumability intact.
- **D18 — the history state is one enum: `ok | pending | offline | auth | conflict | blocked |
  degraded`, plus a list of open alerts (`refused`, `auth`, `conflict`, `blocked`, `degraded`,
  `offline>24h`).** A state answers "can it push now"; alerts answer "does a human need to
  act". `pending` = unpushed commits inside the 30 s window.
- **D19 — alert state lives in memory in the serve process and in `admin.health`.** The menu
  bar reads it over the same status path it already uses for daemon health (one notion of
  health). Refused paths also go to the log; nothing new is persisted in the vault.
- **D20 — the workspace sweep runs every 24 h under serve, and on the first serve with no
  sweep stamp.** The stamp lives in the instance's derived root (machine-local, not in the
  vault). One sweep per day bounds the number of "workspace" commits.
- **D21 — the workspace sweep stages already-tracked paths whatever their size; the 1 MiB cap
  applies to untracked paths.** A tracked file is already in history; leaving its
  modification out would keep the tree dirty forever and re-trigger boot recovery.
- **D22 — boot recovery stages what the watcher batch would (tracked modifications,
  indexable and `.a2kay/` paths); the rest waits for the sweep.** It keeps the recovery
  commit about entities, and a tree left dirty only by untracked non-entity files does not
  trigger recovery on every boot.
- **D23 — the refuse-list matches the basename, case-insensitively, with `fnmatch`.**
  `*token*` must catch `API_TOKEN.txt` in any folder; a path match would need a pattern per
  depth.
- **D24 — (removed 2026-09-30 with the trash; see D10).**
- **D25 — the generated `.gitignore` becomes an a2kay managed region.** Uses the shelf
  `managed-region` package so an existing owner `.gitignore` (with `Assets/*`) gains
  `.*.tmp` and `*.conflict.*.md` without losing its own lines.
- **D26 — `A2kay-Job-Run` carries a run id the spawner mints before spawning and stores in
  the lease's claims.** The lease already scopes exactly one run
  (`services/jobs/spawner.py:55`), so the principal resolver can read both from one place.
- **D27 — audit schema version 2 adds `session_id`; `principal` becomes the resolved
  principal.** D7 makes `principal` `mcp:<client>`, which alone would merge two sessions of
  one client and break the serve-single-owner guarantee; keeping the session id beside it
  preserves that guarantee.
- **D28 — a verb invoked inside an audited call reuses the outer trace id and principal.**
  One user act is one trace, even when a router calls another verb in-process.
- **D29 — `HealthResult` keeps its git fields under a `history` block; `git_identity` is
  dropped.** The server supplies identity per commit (D6), so a missing identity is no longer
  a readiness failure.
- **D30 — the validation gate and its baseline stay, unwired from commits.** Removing them is
  out of scope; the gate still serves `admin.baseline_validation` and tests. See Risks.
- **D31 — ADR 0040 records this change.** Highest existing ADR is 0039.

Amendment 2026-09-30 (owner decisions after the first build; bead a2kay-06d items 3-5):

- **D32 — merge, not rebase.** Both machines' commits stay as they happened, with their
  trailers; a rebase would rewrite the local ones and their shas. The merge commit's
  principal is `sync`. Conflict markers include the common base (`diff3`), so whoever
  resolves sees what each side changed.
- **D33 — before merging, the sync commits hand edits** (the watcher batch's selection)
  inside the write scope, so a verb cannot write mid-merge and an unbatched edit is not
  overwritten. A local change the merge would still overwrite (an untracked file the remote
  now tracks) leaves everything as it was: state `blocked`, alert, nothing merged.
- **D34 — a merge conflict locks the whole knowledge base.** The lock is git's own merge in
  progress (`MERGE_HEAD`): it survives a restart, and `git merge --abort` releases it too.
  While locked every verb refuses — reads included, since the files hold markers — except
  `admin.health`, `admin.history_status`, `admin.instance_info` and `admin.sync`. History
  commits nothing (a commit would conclude the merge), the watcher neither re-indexes nor
  commits, and nothing is pushed. The refusal says: resolve it in the vault folder, by hand
  or with an AI that has file access, then run `a2kay sync`.
- **D35 — the sync finishes the merge once no conflicted file holds a marker.** The paths
  are remembered in the status file, because a person who ran `git add` has cleared git's
  own list; each is staged as it stands, edited or deleted. Nobody runs git by hand.
- **D36 — `a2kay sync` reaches a running server through a request file**
  (`<derived root>/sync-request`), which the sync service reads every tick; the CLI waits
  for the status file to report a sync newer than its request. The CLI cannot open the vault
  while serve holds it, and a file needs no new network surface or token. With no server
  running, `a2kay sync` does the sync itself. The menu bar writes the same file.

## Rejected alternatives

- **Per-entity timer coalescing (commit after N seconds of quiet per entity).** Adds pending
  state, a shutdown flush and a crash window, puts many trace ids in one commit, and merges
  the step a restore wants to undo (D3).
- **`git add -A` staging.** It is how credentials reached the remote; it also sweeps 3150
  untracked scratch files into a verb's commit. Exact paths plus a refuse-listed sweep
  replace it (D4, D5).
- **Parking a diverged branch on a backup ref and resolving with the server stopped (first
  build, reversed 2026-09-30).** Kept the tree free of markers, but two machines never
  converged without an operator. The server now merges (D11) and a conflict locks the
  knowledge base (D34), so markers never reach an agent.
- **Staged conflicts: resolve whole entities through verbs, never markers on disk.** The
  better design; parked in bead a2kay-8tp until conflicts happen often enough to pay for it.
- **A separate event-log history store (DuckDB or JSONL of changes).** A second truth that can
  drift from files; git already versions the files, and trailers give the index (D14).
- **Sibling conflict files for divergence.** Litter the vault, get indexed as entities, and
  still need a human.

## Risks / Trade-offs

- [First boot on the owner's vault commits a lot] → recovery commits ~550 modified files and
  untracked entity files in one commit; the first sweep then commits small untracked files.
  Mitigation: migration step 2 below — tighten `.gitignore` before the first serve;
  `a2kay admin history status` lists what is pending.
- [Sweep commits junk (html caches, scratch json)] → it is history, not loss; `.gitignore`
  entries stop it going forward. The 1 MiB cap and refuse-list bound the damage.
- [A secret with an unexpected name slips the refuse-list] → the list catches the common
  names; the owner's purge on 2026-09-28 showed the real ones. Refused paths alert, so the
  list is observable; extending it is a code change with a test.
- [Commit per verb bloats history] → one small commit per write; jobs like
  `project_attachment` add one commit per entity. Accepted: granularity is what restore needs.
- [Commit latency inside the write scope] → `git commit` of a few paths is tens of ms off the
  event loop; the scope is held, so writes serialize behind it. Accepted for a single-owner
  vault; measure in tests with a timing budget.
- [Keychain HTTPS cannot push from launchd] → startup push check raises `auth`; docs
  recommend an SSH deploy key.
- [Validation gate loses its callers] → the gate and baseline become reachable only from
  `admin.baseline_validation` and tests. Owner decision needed on deleting or reusing them
  (e.g. reporting new violations on the watcher batch).
- [Stale `index.lock` blocks commits forever] → `degraded` alert; the operator removes it.
  Deleting it automatically could corrupt a live git process.

## Migration Plan

1. Before upgrading: the owner confirms `git status` of `~/Documents/Knowledge`, adds
   `.gitignore` lines for scratch, html caches and json dumps that should never be in
   history (the sweep would otherwise commit those under 1 MiB). Secrets were purged
   2026-09-28; run `a2kay admin history status` once the new build is installed to see what
   would be refused before starting serve.
2. Switch the remote to an SSH deploy key with write access (`git remote set-url origin
   git@github.com:...`), since the keychain helper is unavailable to launchd.
3. First `serve`: boot recovery makes one "recovered" commit (tracked modifications and
   entity files); the first workspace sweep commits the remaining small untracked files and
   lists `too_large`/`refused` paths. The push service pushes both.
4. Remove any hand-installed `.git/hooks/pre-commit` from `admin.install_precommit_hook`
   (server commits skip it anyway; a manual `git commit` would still run it).
5. Unset `A2KAY_SYNC_MODE` in launchd and shell profiles; it is ignored.
6. Rollback: revert the build. History is plain git; nothing to undo in the vault. Commits
   already pushed stay.

## Open Questions

- Whether the 24 h `offline` alert threshold and 30 s push delay need to be settings. Both are
  constants for now; making them settings later changes no spec.

## As built (2026-09-29)

Where the implementation differs from the decisions above, and why:

- **D19 — history state is also written to a machine-local file** (`<derived root>/history-status.json`).
  `admin health`, `admin history_status`, `a2kay status` and the menu bar run in processes other
  than serve, so an in-memory state alone could not reach them. Nothing is written to the vault.
- **D12 — the operator verbs are `admin history_status`, `admin history_push`, `admin sync`**
  (and `a2kay sync` as its short form). The CLI has one level of verbs under a router, so
  `history status` could not be a sub-group.
- **D11 — startup order.** Boot recovery commits before the sync service's first fetch, so a
  clone that is behind merges the remote on top of its recovery commit. Push access is
  established by the first fetch and the first push (a refused push alerts `auth` then), not
  by a separate dry-run.
- **D25 — the managed `.gitignore` region is kept current on every start**, wherever a2kay runs
  with that folder as its vault; lines outside the region are never touched.
- **D2 — `git-porcelain` 0.2.0** adds `commit_paths`, `status`, `log_grep`, `show_at`, `head`,
  `push`/`fetch` with `RemoteError(reason)`, `is_ancestor`, `upstream`, `merge` and `finish_merge`, and fixes `dirty_rels`,
  which returned git's quoted octal form for non-ASCII paths (the owner's vault has Cyrillic names).
- **D34 — the lock check tolerates a process that cannot start git.** A job's child runs under a
  process-count limit, so the first lock check there cannot run `git rev-parse`; it reads as
  unlocked and tries again on the next verb. Only the server's own process merges, so a job child
  never holds a merge of its own to protect.
- **D12 — `a2kay sync` exits non-zero** when the sync left the owner something to do
  (`conflict`, `blocked`, `auth`), wherever it ran, so a script can tell.
- **Found, not fixed here:** moving a leaf entity leaves its `{stem}.attachments/` folder behind
  (`services/files/placement.py:relocate` moves only the file). Tracked as a bead.
