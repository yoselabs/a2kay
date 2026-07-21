# Design — serve-owner-conflict-error

## Restart/no-restart matrix (the core decision)

A dead or unhealthy child falls into exactly one bucket; the bucket decides whether
`supervise()` respawns:

| Verdict            | State      | Auto-restart? | Why |
|--------------------|------------|---------------|-----|
| child crashed / killed / OOM | `down` | **yes** (backoff-capped) | transient; a fresh child fixes it |
| startup timed out  | `down`     | yes (counts against budget) | slow/wedged boot; retry, but bounded |
| owner-conflict (another process holds the single-writer lock) | `conflict` | **no** | restarting cannot win the lock; human must quit the other owner |
| version-skew (checkout newer than running server) | `skewed` | **no** (already shipped) | other sessions may be attached; human restarts deliberately |
| healthy            | `up`       | n/a — resets the restart budget | — |

`conflict` and `skewed` are **terminal** for the auto-loop: `supervise()` leaves
them untouched until the human acts (Restart, or quitting the other owner). Only
`down` from a recoverable exit feeds the backoff loop.

## Layer 1 — `supervise()` on the supervisor core

`OwnerDaemon` gains one timer-facing method the menu-bar app calls in place of
`poll_once()`:

```
supervise():
  if state in {conflict, skewed, stopping, idle}: return state   # terminal / not our loop
  h = poll_once()                       # updates state from the live child
  if h.status == "up":                  # healthy — forgive past failures
      reset restart budget + backoff
  elif state == conflict:               # poll_once classified a fresh conflict
      return state                      # never restart into a lock
  elif state == down:                   # recoverable death
      if clock() < backoff_until: return state          # still cooling off
      prune restart_times older than restart_window
      if len(restart_times) >= restart_budget:
          settle_down("restart budget exhausted: N in {window}s")   # stop storming
      else:
          restart_times.append(clock())
          backoff_until = clock() + min(base * 2**(len-1), cap)
          start()                       # respawn (records its own up/down/conflict)
  return state
```

- **Backoff:** exponential per consecutive failure, `base=1s`, `cap=30s`; a rolling
  window `restart_window=60s` with `restart_budget=5`. Exceeding the budget settles
  `down` (a legible "budget exhausted" reason) rather than looping forever — a
  crash-loop (e.g. a corrupt sidecar) surfaces to the human instead of thrashing.
- **Budget reset on health:** a successful `up` clears `restart_times`/`backoff_until`
  so an isolated crash-a-week never accumulates toward the cap.
- All new effects ride the existing injected `clock`/`sleep`, so the whole loop is
  unit-tested with a fake child + scripted clock — no real server, no timing flake.

**Exit classification.** `_failure_reason(code)` (which already text-detects the
conflict from the log tail) is refactored to `_classify_exit(code) -> Health` that
returns `status="conflict"` for the owner-conflict tail and `status="down"`
otherwise. `start()`, `poll_once()`, and `_apply()` all route through it, and
`_apply` maps `conflict -> DaemonState.conflict`. This keeps one place that decides
"is this exit a conflict?".

## `conflict` as a first-class state

`DaemonState` gains `conflict`. `state_view.py` gives it a distinct glyph
(`⛔`) and a status line ("another owner already holds this vault — quit it, then
Restart"); `_RESTARTABLE` keeps `conflict` restart-enabled (the human *can* click
Restart once they've quit the other owner) but the **auto**-loop never does.
`a2kay status` already turns a down server into a legible line; no change needed
there beyond the reason text the supervisor now carries.

## Layer 2 — LaunchAgent login item

A GUI-free module `a2kay.owner_login_item` renders and manages a per-user
`~/Library/LaunchAgents/<label>.plist`.

- **Label:** `dev.a2kay.menubar` for the default instance (matches the bundle id in
  `build_app.sh`), `dev.a2kay.menubar.<instance>` otherwise — unique per instance.
- **What it launches:** exactly what the `.app` launcher runs today —
  `uv run --project <checkout> --extra desktop python -m a2kay.menubar.app` — with:
  - `EnvironmentVariables = {A2KAY_VAULT: <vault_root>}` (+ `A2KAY_CONFIG_HOME` when
    the installing env has one), so the login-item serves the same vault the app
    does, independent of cwd.
  - `WorkingDirectory = <checkout>`.
  - `RunAtLoad = true`, `KeepAlive = true` — launchd starts it at login and
    relaunches the supervisor if it ever dies. (Layer 1 keeps the *serve child*
    alive; `KeepAlive` keeps the *supervisor* alive — the two layers compose.)
  - `StandardOutPath`/`StandardErrorPath = <config>/<instance>/login-item.log`.
  - `uv` is resolved to an absolute path at install time (`shutil.which("uv")`),
    because launchd runs with a minimal `PATH`.
- **CLI verb:** `a2kay owner-login-item install | uninstall | status`.
  - `install` → render plist, write it, `launchctl bootstrap gui/$UID <plist>`
    (fallback `launchctl load`).
  - `uninstall` → `launchctl bootout gui/$UID/<label>` (fallback `unload`), remove
    the plist.
  - `status` → report file presence + `launchctl print gui/$UID/<label>` liveness.
- **Testability:** the module splits into a pure `render_plist(...) -> str` and
  install/uninstall/status that take an injectable `agents_dir: Path` and a
  `run_launchctl: Callable`. Tests render the plist (assert Label/ProgramArguments/
  KeepAlive/env) and exercise install→status→uninstall against a temp `agents_dir`
  with a fake `run_launchctl`, never touching the real `~/Library/LaunchAgents` or
  loading anything into the user's launchd.
- **Menu:** a "Start at login" checkable item reflects `status()` and toggles
  `install`/`uninstall`. Thin, manual-verified, like the rest of the shell.

## Boundaries preserved

`owner_login_item` is **core** (GUI-free, imported by `__main__` for the verb), so
the import-linter "desktop shell stays optional" contract (`a2kay.serve`/`__main__`/
`owner_daemon` must not import `a2kay.menubar`) still holds — the login item shells
out to the menubar entry point as a subprocess string, it does not import it. `rumps`
stays a desktop-only extra.

## Alternatives considered

- **`open -a a2kay.app` from the plist** — rejected: `open` returns immediately, so
  `KeepAlive` would relaunch it in a loop. Running the module directly gives launchd
  a real long-lived process to supervise.
- **Auto-restart inside `poll_once()`** — rejected: `poll_once` is a pure health
  read used by `a2kay status`; folding a side-effecting respawn into it would make a
  status check mutate the world. `supervise()` is the explicit "read **and** heal"
  entry point; `poll_once()` stays read-only.
- **Unbounded restart** — rejected: a genuinely broken vault (corrupt sidecar,
  bad config) would thrash forever and hide the real failure. The budget converts a
  crash-loop into one legible `down`.
