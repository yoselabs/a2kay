## MODIFIED Requirements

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
5. re-index every path the merge changed;
6. push.

A failed LFS download SHALL be classified like a failed fetch and SHALL skip the merge. Pushes
and syncs SHALL NOT run at the same time. A push rejected because the remote moved SHALL sync
and push again. The sync SHALL hold the write scope while it commits and merges, so no verb
writes mid-merge. It SHALL NEVER rebase and SHALL NEVER force-push. When `history.remote` is
`off`, the server SHALL commit and SHALL NOT contact any remote.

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

## ADDED Requirements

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
