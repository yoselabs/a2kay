## Why

The menu-bar app called `OwnerDaemon.start()` on the AppKit main thread, in `__init__`, and again from the 3-second tick (`supervise()` respawns a crashed child) and from Restart. `start()` blocks until the serve child is up, up to the 300 s startup budget a cold index of the vault needs. While it blocks, the menu bar shows nothing or freezes: no icon, no clicks, and Quit cannot run. Reproduced 2026-10-03 against a 10k-entity vault: after 60 s the app was still inside `start()`. Alex, 2026-10-03: "we need to fix menu".

## What Changes

- `a2kay/menubar/worker.py` (rumps-free): a single background worker that runs one supervisor call at a time (`start`, `supervise`, `restart`); a submit while one runs is dropped, not queued; `close(timeout)` waits for the running call.
- The menu-bar app paints from daemon state on the main thread only; start, the tick's supervise, and Restart go through the worker. Quit stops the child, then closes the worker, then quits.

## Capabilities

### Modified Capabilities
- `owner-daemon-supervisor`: the menu stays responsive while the daemon starts.

## Impact

`src/a2kay/menubar/worker.py` (new), `src/a2kay/menubar/app.py`. No serve or daemon change.
