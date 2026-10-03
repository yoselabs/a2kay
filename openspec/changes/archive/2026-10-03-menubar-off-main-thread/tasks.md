## 1. Worker

- [x] 1.1 Tests: a submitted call runs off the calling thread; a submit while busy is dropped; close waits for the running call; an exception in a call leaves the worker usable.
- [x] 1.2 `menubar/worker.py`; app routes start/supervise/restart through it; Quit stops, closes, quits.

## 2. Run

- [x] 2.1 Launch against a large vault: the menu appears at once and Quit exits while the daemon is still starting.
