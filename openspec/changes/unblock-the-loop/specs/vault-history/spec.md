## MODIFIED Requirements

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
