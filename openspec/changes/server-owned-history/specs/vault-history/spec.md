## Purpose

Every change to the vault lands in git history automatically, so anything can be recovered —
the consumer never sees git. The server owns the history: it commits exactly what each write
touched, labels every commit with the entity, principal and trace that caused it, never
commits a secret, never forgets a deletion, and pushes to a private remote without ever
pulling into the working tree.

## ADDED Requirements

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
`job:<name>`, `cli`, or `fs` (an out-of-band edit); and one `A2kay-Trace: <trace id>`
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

### Requirement: The watcher commits out-of-band edits as one batch

When the on-serve watcher handles a debounced burst, history SHALL commit, as one commit
labelled "external edit" with principal `fs`, every changed indexable path and every changed
path under `.a2kay/` (subject to the refuse-list). The watcher SHALL NOT need to tell a2kay's
own writes from outside edits: a verb commits before the debounce fires, so its paths are
already clean; a server write still dirty when the batch runs SHALL be committed in the batch.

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
— for an untracked path — no larger than 1 MiB. A path already tracked SHALL be staged
whatever its size. The sweep SHALL report the paths it did not stage, by reason (`refused`,
`too_large`), through the history status.

#### Scenario: Small workspace files are committed, large ones reported

- **GIVEN** an untracked `drafts/acme-notes.txt` of 4 KB and an untracked `drafts/deck.pptx`
  of 20 MB
- **WHEN** the workspace sweep runs
- **THEN** `acme-notes.txt` is committed in a "workspace" commit
- **AND** `deck.pptx` stays untracked and is listed as `too_large` in the history status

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

### Requirement: Deletion never forgets

Deleting an entity SHALL commit the removal of its note and of its attachments directory, so
both remain recoverable from history and the remote. Attachment bytes under the entity that
are not tracked by git SHALL be moved to `.a2kay/trash/<type>/<id>/<timestamp>/`, never
unlinked. No verb SHALL purge history or trash.

#### Scenario: A deleted entity's attachments are kept

- **GIVEN** project "Acme Rollout" with a tracked `brief.pdf` and a gitignored `recording.m4a`
  in its attachments directory
- **WHEN** `delete` removes the project
- **THEN** one commit removes the note and `brief.pdf`, which remain readable at the previous
  commit
- **AND** `recording.m4a` is moved under `.a2kay/trash/project/` and still exists on disk
- **AND** no attachments directory is left orphaned beside the removed note

### Requirement: The remote is push-only

When `history.remote` is `auto` and the vault has an upstream remote, a serve service SHALL
push the current branch about 30 seconds after the last commit, with at most one push in
flight, and SHALL fetch about every 10 minutes. The server SHALL NEVER pull, merge or rebase
into the working tree at runtime. When `history.remote` is `off`, the server SHALL commit and
SHALL NOT contact any remote. On start, the server SHALL check push access and report the
result.

#### Scenario: A commit reaches the remote without a sync call

- **GIVEN** a served vault with a reachable upstream
- **WHEN** a verb commits
- **THEN** within about 30 seconds the commit is on the remote branch

#### Scenario: Remote off keeps history local

- **GIVEN** `history.remote: off`
- **WHEN** a verb commits
- **THEN** no push or fetch runs

#### Scenario: The server never merges remote work into the tree

- **GIVEN** a remote branch with a commit the local branch lacks
- **WHEN** the fetch runs
- **THEN** the working tree and the local branch are unchanged

### Requirement: Push failures are classified and alerted

A push or fetch failure SHALL be classified as `offline` (network), `auth` (credentials
refused) or `diverged`. `offline` SHALL retry with backoff and SHALL raise an alert only when
commits have stayed unpushed for more than 24 hours. `auth` SHALL NOT retry and SHALL raise an
alert at once. The branch is `diverged` when `origin/<branch>` is not an ancestor of `HEAD`;
then the server SHALL push `HEAD` to `refs/heads/a2kay/diverged/<instance>/<YYYYMMDD-HHMM>`,
SHALL NOT force-push the branch, and SHALL raise a `diverged` alert. A server started on a
clone whose upstream is ahead SHALL be `diverged` before its first commit.

#### Scenario: A diverged branch is parked, not forced

- **GIVEN** the remote branch gained a commit from another machine and the local branch has
  its own commit
- **WHEN** the push service runs for instance `kay-demo`
- **THEN** `HEAD` is pushed to `a2kay/diverged/kay-demo/<stamp>` and the remote branch is
  unchanged
- **AND** the history status is `diverged`

#### Scenario: A short outage raises no alert

- **GIVEN** a remote unreachable for ten minutes
- **WHEN** the push service retries
- **THEN** the state is `offline` and no alert is raised

#### Scenario: Refused credentials alert at once

- **WHEN** a push is rejected for authentication
- **THEN** the state is `auth`, an alert is raised, and the push is not retried until the
  operator acts

### Requirement: The operator resolves history from the CLI

The system SHALL provide CLI-only `a2kay admin history status`, `a2kay admin history push` and
`a2kay admin history resolve`. `status` SHALL report the state (`ok`, `pending`, `offline`,
`auth`, `diverged`, `degraded`), unpushed commit count, dirty path count, the last sweep's
unstaged paths by reason, and open alerts. `push` SHALL run one push attempt now. `resolve`
SHALL refuse to run while a server owns the vault; otherwise it SHALL rebase the local branch
onto the remote, stop on a conflict for a human to fix in an editor, and reconcile the index
once the rebase completes. None of these SHALL be on the MCP or HTTP surface.

#### Scenario: Resolve refuses while the server runs

- **GIVEN** a running server owning the vault
- **WHEN** the operator runs `a2kay admin history resolve`
- **THEN** it exits with an error naming the owner and changes nothing

#### Scenario: History verbs are operator-only

- **WHEN** the MCP and HTTP surfaces are enumerated
- **THEN** no `history` verb appears on either

### Requirement: An entity's versions are found through its trailer

History SHALL answer `log(uri, limit)` with the commits whose `A2kay-Entity` trailer equals
the entity's URI, newest first, and `read_at(path, rev)` with a file's content at a commit.
A point in time SHALL mean commit time.

#### Scenario: The log of an entity lists its versions

- **GIVEN** company "Fabrikam" created and then updated twice
- **WHEN** history is asked for its log
- **THEN** three commits are returned, newest first
