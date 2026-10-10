## 1. Tests first

- [x] 1.1 `tests/services/test_history.py`: the watcher's status forced to hold `index.lock`
  while a verb commits; a second process holding the write lock; a writer that never gets the
  lock queues; a given-up commit is `pending` and made first; a path changed again goes with
  the later change
- [x] 1.2 `tests/usecases/history/find_out_who_changed_what.feature` (`@bug:a2kay-mzfh`)

## 2. Implementation

- [x] 2.1 `services/git_write_lock.py`: thread lock plus `flock`, re-entrant, with a timeout
- [x] 2.2 `GitHistory`: status and commit under the lock; given-up commits queued; `pending`
- [x] 2.3 `HistorySync`: merge, LFS checkout and finish under the lock
