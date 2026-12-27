---
id: 0040
title: The server owns the vault's history
statement: The server owns history: every write is one commit of exactly its paths, it syncs with the remote, a delete is a commit, a merge conflict locks the knowledge base, and git is not an agent tool.
concerns: [history]
status: accepted
decided_by: Alex
updated: 2026-10-09
---

# 0040 — The server owns the vault's history

## Decision

1. **One write scope** (`core/writes/write_scope.py`): the process-global write guard plus a collector of every path written, moved or removed inside it. The file storage, ontology store, feedback, context overlay and validation baseline report their paths as they touch them. The outermost scope commits once on exit — even when its body raised, because the files that landed are the truth. Nested scopes join the outer one; migration runs in one named batch.
2. **History port** (`services/history.py`): `GitHistory` commits exactly the collected paths with the principal as author, `a2kay` as committer, no hooks, and trailers `A2kay-Entity`, `A2kay-Principal`, `A2kay-Trace`, `A2kay-Path` (moves) and `A2kay-Job-Run`. A commit failure is retried, then reported as `degraded`; it never fails the write, and a held `index.lock` is never removed. `NullHistory` records nothing. The git primitives live in the shelf's `git-porcelain`.
3. **The call context** (`core/calls/call_context.py`): `@audited` mints the trace id and resolves the principal (`mcp:<client>`, `job:<name>`, `cli`) before the verb runs, so the audit row, the commit and the change event carry the same values. The MCP session id moves to its own audit column (schema v2).
4. **Outside a verb**: boot commits what a crash or a stopped server left dirty before any service starts; the watcher commits each burst of hand edits as "external edit" (principal `fs`); a daily sweep commits the rest — tracked paths at any size, untracked ones up to 1 MiB — and reports what it left out.
5. **Refuse-list**: one list for every file, naming secret files only — `.env`, `.env.*`, `.envrc`, `*.pem`, `*.key`, `credentials`, `credentials.json`, `client_secret*.json`, `.npmrc`, `.pypirc`, `.netrc`, `.git-credentials` and the SSH private keys by name. No staging path ever adds a file so named. A verb refuses a matching name before writing (`secret_file_name`), so nothing a verb writes is ever silently left out; the staging refuse-list stays as the backstop for hand-placed files.
6. **A delete is a commit**: the note and its attachments directory leave the disk, and the removal is committed; earlier commits and the remote keep them. No trash folder, no purge verb.
7. **The server syncs with the remote**: it pushes ~30 s after the last commit; at start, every ~10 min and after a rejected push it fetches, commits any hand edit still waiting, merges the remote branch (fast-forward, or a merge commit by principal `sync`; never a rebase, never a force), re-indexes what arrived and pushes. The write scope is held while it commits and merges. `offline` backs off and alerts after 24 h; `auth` alerts at once and stops; `blocked` (a local file the merge would overwrite) changes nothing and alerts. `A2KAY_HISTORY_REMOTE=off` keeps history local. The state is written to a machine-local status file that `admin health`, `admin history_status`, `a2kay status` and the menu bar read.
8. **A merge conflict locks the knowledge base**: the merge is left in progress with markers (base included) and every verb refuses — reads too — except `admin.health`, `history_status`, `instance_info` and `sync`; history commits nothing, the watcher does nothing, nothing is pushed. The lock is git's own `MERGE_HEAD`, so it survives a restart. The owner fixes the files in the vault folder, by hand or with an AI that has file access, and runs `a2kay sync`, which finishes the merge once no marker is left. A periodic sync never finishes it on its own.
9. **Owner commands, never agent tools**: `a2kay sync` (also `admin sync`) and the menu bar's "Sync now"; with a server running, both call `admin sync` on the server's CLI endpoint; `admin history_status` and `history_push`. `A2KAY_SYNC_MODE`, intro's git block and the pre-commit hook are gone.

## Rejected

- **A per-entity time window before committing.** Pending state, a shutdown flush, one commit carrying many traces, and it merges the step a restore wants to undo. Jobs do not write one entity in a loop; batching exists where it helps (the watcher, migration).
- **`git add -A` on a write.** It is how credentials reached the remote, and it sweeps an external edit or scratch files into a verb's commit under the wrong name.
- **Never pulling; parking a diverged `HEAD` on a backup ref for an operator to rebase with the server stopped** (the first build). No markers ever reached a file, but two machines never converged without an operator. The lock gives the same guarantee to agents — they never see a marker — while sync works.
- **Staged conflicts resolved as whole entities through verbs.** Better, and parked (bead a2kay-8tp) until conflicts are frequent enough to pay for it.
- **A separate change log (DuckDB or JSONL) as the history.** A second truth that drifts from the files; git already versions them, and the trailers are the index.
- **Sibling conflict files for divergence.** They litter the vault, get indexed, and still need a human.
- **A trash folder for deleted entities** (the first build). Git already keeps them; a second copy outside git only grows.

## History

- 2026-09-29: decided (Alex, after an audit of the MCP surface and three design reviews; OpenSpec change `server-owned-history`).
- 2026-09-30: amended before the change was archived: no trash, the server syncs with the remote, a merge conflict locks the knowledge base (Decision 6-8 above; the first build's trash folder and park-on-a-backup-ref are under Rejected).
- 2026-10-02 (a2kay-oub, owner): refuse-list amendment: a note, meaning indexable markdown outside an attachments folder, is spared `*secret*` and `*token*`, which named knowledge as often as credentials and left those writes uncommitted.
- 2026-10-09 (a2kay-npdx, owner; change secret-names): refuse-list replaced (Decision 5 above). The earlier list was: `.env*`, `.envrc`, `*secret*`, `*token*`, `credentials*`, `*.pem`, `*.key`, `id_rsa*`.
- 2026-10-09 (cli-through-the-server): Decision 9 changed: with a server running, `a2kay sync` and the menu bar's "Sync now" call `admin sync` on the server's CLI endpoint; the request file is gone.
