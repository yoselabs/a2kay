# vault-history Specification

## Purpose
Every change to the vault lands in git history automatically, so anything can be recovered —
the consumer never sees git. The server owns the history: it commits exactly what each write
touched, labels every commit with the entity, principal and trace that caused it, never
commits a secret, and keeps a deleted entity in history. It syncs with a private remote on
its own; a merge conflict locks the knowledge base until a person resolves it in the folder.

## Requirements

### Requirement: Every vault write runs inside one write scope

Every writer of files under the vault root — the entity store (create, save, move, remove,
overlay, attach, companions, type rewrite, projection mark), attachment bytes, feedback,
ontology persist and delete, the validation baseline, the distilled context document,
migration and the watcher batch — SHALL run inside the one write scope. The write scope SHALL
be the only critical section for vault writes: it serializes writers, collects the
vault-relative paths the writer touched, and hands them to history. A scope entered while
another scope of the same task is open SHALL nest (depth increments) and SHALL NOT commit;
the commit SHALL fire on exit of the outermost scope. The in-memory store SHALL use the same
scope with a history that records nothing.

#### Scenario: A verb is one commit

- **GIVEN** a git-tracked vault with a clean working tree
- **WHEN** `create` makes project "Acme Rollout" with one attachment
- **THEN** exactly one commit is added
- **AND** it contains the project note and its attachment and nothing else

#### Scenario: A nested scope does not commit early

- **GIVEN** a verb whose write calls another writer that enters the scope again
- **WHEN** the verb completes
- **THEN** one commit holds the paths of both writers

#### Scenario: An ontology write is serialized and committed

- **WHEN** a kind definition is persisted through the ontology store
- **THEN** it runs under the same scope as entity writes and its file is committed

#### Scenario: The in-memory store commits nothing

- **GIVEN** the in-memory entity store
- **WHEN** a verb writes through it
- **THEN** the scope serializes the write and no git command runs

### Requirement: A verb commit stages exactly the paths it touched

The file storage SHALL report every path it writes, moves (old and new) or removes to the
write scope's touched-path collector at the moment it does so. A commit made on exit of a
write scope SHALL stage exactly the paths that scope collected and SHALL NOT stage any other
path; staging SHALL read the collector only, never a write's returned outcome. It SHALL NOT use a whole-tree add. A scope that touched no path, or whose touched
paths carry no change, SHALL make no commit.

#### Scenario: An unrelated dirty file stays out of a verb commit

- **GIVEN** an untracked `scratch.txt` at the vault root
- **WHEN** `update` changes person "Robin Vale"
- **THEN** the commit contains only Robin Vale's note
- **AND** `scratch.txt` is still untracked

#### Scenario: A move stages both paths from the collector

- **WHEN** `move` places decision "Adopt Fabrikam CRM" under a different project
- **THEN** the commit stages the old path as removed and the new path as added
- **AND** both paths came from the write scope's collector, not from the move's outcome

#### Scenario: A no-op write makes no commit

- **WHEN** a write scope exits having changed no file content
- **THEN** no commit is created

### Requirement: Commit granularity is one per outermost scope, with explicit batches

History SHALL commit once per outermost write scope and SHALL NOT hold changes in a time
window. A loop that performs many writes as one operator act — migration and link-name resync
— SHALL wrap its loop in one named batch scope, which commits once on exit under the batch's
label. A job that calls N verbs SHALL produce N commits.

#### Scenario: Migration is one commit

- **GIVEN** a migration manifest of three entries for "Acme", "Fabrikam" and "Sam Okoro"
- **WHEN** the migration writer applies it
- **THEN** one commit holds all three entities

#### Scenario: A job's verbs commit separately

- **WHEN** a job creates two entities through two `create` calls
- **THEN** two commits are added, each carrying the job's run trailer

### Requirement: Every commit carries trailers naming what caused it

Every server commit SHALL carry: one `A2kay-Entity: kay://entity/<type>/<id>` trailer per
entity it touched; one `A2kay-Principal: <principal>` trailer whose value is `mcp:<client>`,
`job:<name>`, `cli`, `fs` (an out-of-band edit) or `sync` (a merge of the remote); and one `A2kay-Trace: <trace id>`
trailer. A move SHALL add `A2kay-Path: <old> -> <new>`. A commit made during a job run SHALL
add `A2kay-Job-Run: <run id>`. The commit author SHALL be the principal and the committer
SHALL be `a2kay`. The identity SHALL be supplied by the server per commit; an unset git user
identity SHALL NOT block a commit.

#### Scenario: A verb commit names its entity, principal and trace

- **GIVEN** an MCP client named `claude-code`
- **WHEN** it updates person "Robin Vale" (`kay://entity/person/robin-vale`)
- **THEN** the commit carries `A2kay-Entity: kay://entity/person/robin-vale`,
  `A2kay-Principal: mcp:claude-code` and `A2kay-Trace` equal to the audit row's trace id
- **AND** its author is `mcp:claude-code` and its committer is `a2kay`

#### Scenario: A move records the old and new path

- **WHEN** project "Acme Rollout" is moved to a new parent
- **THEN** the commit carries an `A2kay-Path: <old> -> <new>` trailer

#### Scenario: A repository with no user identity still commits

- **GIVEN** a vault repository with no `user.name` or `user.email` configured
- **WHEN** a verb writes
- **THEN** the commit is created

#### Scenario: Every version of an entity is findable across a rename

- **GIVEN** an entity updated, moved, then updated again
- **WHEN** history is searched for commits whose trailer is `A2kay-Entity: <its uri>`
- **THEN** all three commits are found

### Requirement: Staging never adds a refused path

Every staging path — verb commit, watcher batch, boot recovery and workspace sweep — SHALL
refuse any path matching `.env*`, `.envrc`, `*secret*`, `*token*`, `credentials*`, `*.pem`,
`*.key` or `id_rsa*`. A refused path SHALL NOT be staged, the rest of the commit SHALL
proceed, and a `refused` operator alert naming the path SHALL be raised.

#### Scenario: A credentials file is never committed

- **GIVEN** an untracked `.env` and a changed note in the vault
- **WHEN** the workspace sweep runs
- **THEN** the note is committed and `.env` is not
- **AND** the history status shows a `refused` alert naming `.env`

#### Scenario: A verb cannot commit a refused path

- **WHEN** a writer inside a scope touches `notes/api-token.md`
- **THEN** that path is left unstaged and a `refused` alert is raised

#### Scenario: A note about tokens is committed

- **GIVEN** a new note `Researches/7-x/artifacts/token-costs.md`
- **WHEN** it is written through a verb
- **THEN** it is committed

#### Scenario: A token file that is not a note is still refused

- **GIVEN** `Agents/API_TOKEN.txt`, `.env.md` and an attachment `a.attachments/token-x.pdf`
- **THEN** each is refused

### Requirement: The watcher commits out-of-band edits as one batch

When the on-serve watcher handles a debounced burst, history SHALL commit, as one commit
labelled "external edit" with principal `fs`, every changed indexable path and every changed
path under `.a2kay/` (subject to the refuse-list). The watcher skips reconciling a2kay's own
writes (surface-reconciler) but SHALL still run the batch for every burst, including one made
only of a2kay's own writes: a verb commits before the batch runs, so its paths are already
clean, and a server write still dirty when the batch runs SHALL be committed in the batch.

#### Scenario: An edit made in an editor is committed

- **GIVEN** a served vault with a clean working tree
- **WHEN** a human edits person "Sam Okoro" in an editor
- **THEN** after the debounce one commit labelled "external edit" holds the change with
  `A2kay-Principal: fs` and `A2kay-Entity: kay://entity/person/sam-okoro`

#### Scenario: A verb write is not recommitted by the watcher

- **WHEN** a verb writes and commits, and the watcher's burst for that write fires
- **THEN** no additional commit is created

### Requirement: A daily workspace sweep commits the rest of the tree

Once a day under `serve`, and on the first serve after install when no sweep has run, history
SHALL commit, as one commit labelled "workspace", every changed or untracked path not already
covered by a verb or watcher commit, not ignored by `.gitignore`, not on the refuse-list, and
— for an untracked path that the git LFS filter does not own — no larger than 1 MiB. A path
already tracked, or owned by the LFS filter, SHALL be staged whatever its size. The sweep
SHALL report the paths it did not stage, by reason (`refused`, `too_large`, `lfs_missing`),
through the history status.

#### Scenario: Small workspace files are committed, large ones reported

- **GIVEN** an untracked `drafts/acme-notes.txt` of 4 KB and an untracked `drafts/deck.pptx`
  of 20 MB
- **WHEN** the workspace sweep runs
- **THEN** `acme-notes.txt` is committed in a "workspace" commit
- **AND** `deck.pptx` stays untracked and is listed as `too_large` in the history status

#### Scenario: A large file in an attachment folder is committed through LFS

- **GIVEN** an untracked `Notes/lab.attachments/deck.pptx` of 20 MB
- **WHEN** the workspace sweep runs
- **THEN** it is committed as an LFS pointer

### Requirement: A commit failure never fails the write

The file write SHALL be the source of truth and the commit SHALL be best-effort. A failed
commit SHALL NOT fail the verb that wrote the file. History SHALL retry a failed commit three
times with backoff, then log the failure, leave the tree dirty and mark history `degraded`.
History SHALL NOT delete a stale `index.lock`. Commits SHALL run off the event loop while the
write scope is held. Server commits SHALL skip client-side hooks.

#### Scenario: A locked index degrades history, not the write

- **GIVEN** a vault repository whose `.git/index.lock` is held by another process
- **WHEN** `update` changes company "Fabrikam"
- **THEN** the verb succeeds and the file carries the change
- **AND** after three failed attempts history is `degraded`, the lock file still exists and
  the file is uncommitted

#### Scenario: A repository hook cannot block a server commit

- **GIVEN** a `.git/hooks/pre-commit` that always exits non-zero
- **WHEN** a verb writes
- **THEN** the commit is created

### Requirement: Boot turns a dirty tree into one recovery commit

On serve start, before the watcher starts, history SHALL commit every modified tracked path and
every untracked indexable or `.a2kay/` path (subject to the refuse-list) as one commit labelled
"recovered: uncommitted changes found at startup" with principal `fs`. A clean tree SHALL
produce no commit. Paths outside that set wait for the workspace sweep.

#### Scenario: Changes left by a crash are recovered at startup

- **GIVEN** a vault where a note was written but not committed before the process died
- **WHEN** serve starts
- **THEN** one "recovered: uncommitted changes found at startup" commit holds the note
- **AND** it lands before any watcher batch

### Requirement: Deletion is a commit

Deleting an entity SHALL remove its note and its attachments directory from disk and commit
the removal, so both remain recoverable from history and the remote. Nothing SHALL be moved
to a trash folder. No verb SHALL purge history.

#### Scenario: A deleted entity is recoverable from history

- **GIVEN** project "Acme Rollout" with a tracked `brief.pdf` in its attachments directory
- **WHEN** `delete` removes the project
- **THEN** one commit removes the note and `brief.pdf`, which remain readable at the previous
  commit
- **AND** neither the note, nor its attachments directory, nor any trash copy is left on disk

### Requirement: The server syncs with the remote

When `history.remote` is `auto` and the vault has an upstream remote, a serve service SHALL
push the current branch about 30 seconds after the last commit, with at most one push in
flight. Before each push it SHALL upload the git LFS objects the pushed commits reference. At
start and about every 10 minutes it SHALL sync:
1. fetch;
2. download the git LFS objects the remote branch references, before any merge, so that git's
   checkout never downloads;
3. when the remote branch is not an ancestor of `HEAD`, first commit the hand edits left
   dirty (as the watcher batch would);
4. merge the remote branch: a fast-forward when `HEAD` is an ancestor of it, otherwise a merge
   commit with principal `sync`;
5. re-index what the merge changed: the catch-up scan parses only the files the merge
   rewrote (graph-index, size and modified time);
6. push.

A failed LFS download SHALL be classified like a failed fetch and SHALL skip the merge. Pushes
and syncs SHALL NOT run at the same time. A push rejected because the remote moved SHALL sync
and push again. The sync SHALL NOT hold the write scope during any network operation (fetch,
LFS download, push): it SHALL take the write scope only for steps 3 and 4 and the LFS pointer
fill that follows the merge, so no verb writes mid-merge and no verb waits on the network. A
fetch or LFS download that fails SHALL leave the write scope untouched. It SHALL NEVER rebase
and SHALL NEVER force-push. When `history.remote` is `off`, the server SHALL commit and SHALL
NOT contact any remote.

#### Scenario: A commit reaches the remote without a sync call

- **GIVEN** a served vault with a reachable upstream
- **WHEN** a verb commits
- **THEN** within about 30 seconds the commit is on the remote branch

#### Scenario: Work from another machine arrives by itself

- **GIVEN** a served vault with nothing unpushed, and a remote branch that gained note
  "Fabrikam" from another machine
- **WHEN** the sync runs
- **THEN** the local branch fast-forwards, `Notes/fabrikam.md` is on disk and indexed
- **AND** no merge commit is made

#### Scenario: Both machines wrote different entities

- **GIVEN** a local commit to person "Robin Vale" and a remote commit to company "Fabrikam"
- **WHEN** the sync runs
- **THEN** one merge commit with `A2kay-Principal: sync` joins both
- **AND** both entities are indexed and the remote branch equals the local one

#### Scenario: A hand edit waiting for the watcher is not lost to a merge

- **GIVEN** an uncommitted hand edit to person "Sam Okoro" and a remote commit to another note
- **WHEN** the sync runs
- **THEN** the edit is committed as "external edit" before the merge and survives it

#### Scenario: Remote off keeps history local

- **GIVEN** `history.remote: off`
- **WHEN** a verb commits
- **THEN** no push or fetch runs

#### Scenario: A pushed binary reaches the remote's LFS store

- **GIVEN** a verb that committed attachment `scan.png`
- **WHEN** the push runs
- **THEN** a fresh clone of the remote holds the real bytes of `scan.png`

#### Scenario: Binaries from another machine arrive as bytes

- **GIVEN** a remote commit adding attachment `deck.pdf` from another machine
- **WHEN** the sync runs
- **THEN** the local `deck.pdf` holds the real bytes, not a pointer

#### Scenario: A missing LFS object leaves the vault untouched

- **GIVEN** a remote commit whose LFS object cannot be downloaded
- **WHEN** the sync runs
- **THEN** no merge runs, the working tree is unchanged and the knowledge base is not locked
- **AND** the history status reports the failure

#### Scenario: A write during a slow fetch does not wait for it

- **GIVEN** a served vault whose fetch is held open by a fake remote for 30 seconds
- **WHEN** the sync starts and, while the fetch is in flight, `entity.update` writes person
  "Robin Vale"
- **THEN** the update returns and commits before the fetch finishes
- **AND** the sync then merges on top of that commit

#### Scenario: A slow LFS download does not hold the write scope

- **GIVEN** a remote branch whose LFS download is held open by a fake remote
- **WHEN** `entity.create` writes note "Zephyr launch" during the download
- **THEN** the create returns and commits before the download finishes

#### Scenario: A failed fetch never takes the write scope

- **GIVEN** an unreachable remote
- **WHEN** the sync runs
- **THEN** the failure is classified and recorded in the history status
- **AND** the write scope was never entered and no commit was made

#### Scenario: A sync re-indexes only what the merge changed

- **GIVEN** a served vault of 200 indexed entities and a remote commit that changes only
  company "Fabrikam"
- **WHEN** the sync merges it
- **THEN** the re-index parses exactly `Companies/fabrikam.md` and no other vault file
- **AND** `company/fabrikam` is indexed with the remote's content

### Requirement: Remote failures are classified and alerted

A push, fetch or merge failure SHALL be classified as `offline` (network), `auth` (credentials
refused), `blocked` (a local file the merge would overwrite) or `conflict`. `offline` SHALL
retry with backoff and SHALL raise an alert only when commits have stayed unpushed for more
than 24 hours. `auth` SHALL NOT retry and SHALL raise an alert at once. `blocked` SHALL leave
the tree and branch unchanged, name the git error, and raise an alert.

#### Scenario: A short outage raises no alert

- **GIVEN** a remote unreachable for ten minutes
- **WHEN** the push service retries
- **THEN** the state is `offline` and no alert is raised

#### Scenario: Refused credentials alert at once

- **WHEN** a push is rejected for authentication
- **THEN** the state is `auth`, an alert is raised, and the push is not retried until the
  operator acts

#### Scenario: A merge that would overwrite a local file changes nothing

- **GIVEN** an untracked local `drafts/plan.txt` and a remote commit that adds the same path
- **WHEN** the sync runs
- **THEN** the state is `blocked` with an alert, and the local file and branch are unchanged

### Requirement: A merge conflict locks the knowledge base

When a merge conflicts, the server SHALL leave the merge in progress with conflict markers
(showing the common base) in the conflicted files, record those paths in the history status,
and set the state `conflict`. While a merge is in progress — however it started, and across
restarts — every verb on every surface SHALL refuse with an error saying the knowledge base is
in a merge conflict, naming the files, and telling the caller to resolve them in the vault
folder (by hand or with an AI that has file access) and then run `a2kay sync`; except
`admin.health`, `admin.history_status`, `admin.instance_info` and `admin.sync`. While locked,
history SHALL make no commit, the watcher SHALL neither re-index nor commit, and nothing SHALL
be pushed.

A sync run while locked SHALL finish the merge once none of the recorded conflicted files
holds a conflict marker: it stages each as it stands (edited, or deleted), makes the merge
commit, re-indexes, pushes and releases the lock. While a marker remains it SHALL change
nothing and report the files still conflicted. Aborting the merge with git also releases the
lock.

#### Scenario: A conflict locks reads and writes

- **GIVEN** a local and a remote commit that changed the same line of person "Robin Vale"
- **WHEN** the sync runs
- **THEN** the state is `conflict`, `People/robin-vale.md` holds conflict markers, and the
  status names it
- **AND** `read` and `update` on any entity refuse with the merge-conflict error naming
  `People/robin-vale.md` and `a2kay sync`
- **AND** `admin.health` still answers

#### Scenario: The lock survives a restart

- **GIVEN** a vault left in a merge conflict
- **WHEN** serve starts again
- **THEN** verbs still refuse and no recovery commit is made

#### Scenario: Syncing before the markers are gone changes nothing

- **GIVEN** a locked vault whose conflicted file still holds a marker
- **WHEN** `a2kay sync` runs
- **THEN** it reports the file as still conflicted and the knowledge base stays locked

#### Scenario: Syncing after a hand fix finishes the merge

- **GIVEN** a locked vault whose conflicted file was edited by hand to remove the markers,
  without running any git command
- **WHEN** `a2kay sync` runs
- **THEN** a merge commit is made, the file is re-indexed, the branch is pushed, and verbs
  work again

### Requirement: The owner syncs and inspects history from the CLI and the menu bar

The system SHALL provide `a2kay sync` (also `a2kay admin sync`), which runs one sync now and
prints its result: the state, whether anything was merged and pushed, and any conflicted or
blocking paths with what to do. With a server running it SHALL ask that server to sync and
wait for its result; with none running it SHALL sync itself. The menu bar SHALL offer "Sync
now", which asks the running server the same way. The system SHALL also provide CLI-only
`a2kay admin history_status` — the state (`ok`, `pending`, `offline`, `auth`, `conflict`,
`blocked`, `degraded`), unpushed commit count, dirty paths by reason, conflicted paths and
open alerts — and `a2kay admin history_push`, one push attempt now. None of these SHALL be on
the MCP or HTTP surface.

#### Scenario: Sync with a server running goes through the server

- **GIVEN** a running server owning the vault, and a remote commit it has not merged
- **WHEN** the owner runs `a2kay sync`
- **THEN** the server merges and pushes, and the command prints the result and exits zero

#### Scenario: Sync commands are operator-only

- **WHEN** the MCP and HTTP surfaces are enumerated
- **THEN** no `history` or `sync` verb appears on either

### Requirement: An entity's versions are found through its trailer

History SHALL answer `log(uri, limit)` with the commits whose `A2kay-Entity` trailer equals
the entity's URI, newest first, and `read_at(path, rev)` with a file's content at a commit.
A point in time SHALL mean commit time.

#### Scenario: The log of an entity lists its versions

- **GIVEN** company "Fabrikam" created and then updated twice
- **WHEN** history is asked for its log
- **THEN** three commits are returned, newest first

### Requirement: The server makes git LFS work in the vault repository

Before its first commit in a process, and at `serve` start, when the vault is a git
repository, the server SHALL:
- check that git LFS is available;
- write the LFS filter into the repository's local git config, with the filter marked
  required, so that a broken LFS fails staging instead of storing raw bytes;
- install no git hooks.

Each sync SHALL replace LFS pointer files in the working tree with their bytes once the
objects are downloaded, so a clone made before LFS was configured shows real files.

When git LFS is not available, the history status SHALL carry the alert `lfs_missing`, a
write that would store a binary attachment SHALL be refused (entity-attachments), and the
watcher, the sweep and boot recovery SHALL leave paths the LFS filter owns uncommitted and
report them. When `.gitattributes` lacks the current a2kay region, the history status SHALL
carry the alert `attributes_stale` and the server SHALL NOT rewrite it; `a2kay init` does.

#### Scenario: A fresh clone shows bytes after its first sync

- **GIVEN** a clone of the vault made without an LFS filter, holding pointer files
- **WHEN** the server syncs it
- **THEN** the attachment files hold their real bytes

#### Scenario: Without LFS nothing binary is committed

- **GIVEN** git LFS is not available and a PDF was copied by hand into an attachment folder
- **WHEN** the workspace sweep runs
- **THEN** the PDF is not committed and is reported as `lfs_missing`

#### Scenario: A stale attributes region is reported, not rewritten

- **GIVEN** a vault whose `.gitattributes` still carries only `raw/** binary`
- **WHEN** the history status is next written
- **THEN** the history status carries the alert `attributes_stale`
- **AND** `.gitattributes` is unchanged
