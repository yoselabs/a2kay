## Why

Under load a verb's commit and the file watcher's batch met on git's own `index.lock`: the
watcher's `git status` ran outside history's lock and holds the index while it refreshes it.
The verb's commit failed three times and gave up; the file stayed untracked, and the watcher's
next successful commit cleared `degraded`, so nothing said so (a2kay-mzfh).

## What Changes

- One git write lock per repository: a re-entrant thread lock for this process and an
  exclusive `flock` on `a2kay-write.lock` in the git directory for other processes, released
  by the kernel when its holder dies. Verb commits, watcher, recovery and sweep batches (their
  `git status` included), a sync's merge, LFS checkout and finish all hold it.
- A commit still given up (an outside git holding `index.lock`, or the lock not had within its
  timeout) is queued: history stays `degraded` and reports the paths as `pending` until the
  next commit makes them first, under their own label. A path changed again goes with the
  later change, which owns its content now.

## Capabilities

### Modified Capabilities

- `vault-history`: a commit failure queues the commit instead of leaving it to the sweep, and
  a2kay's own writers never race on `index.lock`.

## Impact

`services/git_write_lock.py` (new), `services/history.py`, `services/history_sync.py`;
`HistoryHealth.pending`.
