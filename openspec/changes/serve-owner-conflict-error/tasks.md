# Tasks — serve-owner-conflict-error

## 1. Layer 1 — supervisor self-heal + conflict state

- [x] 1.1 Tests (fake child + scripted clock, in `tests/test_owner_daemon.py`): a
  recoverable child exit → `supervise()` respawns after backoff and returns to `up`;
  a repeat-crashing child → respawns are backoff-spaced and stop at the budget with a
  "restart budget exhausted" `down` reason; an `up` poll resets the budget/backoff.
- [x] 1.2 Tests: an owner-conflict exit settles `DaemonState.conflict` (not `down`),
  and `supervise()` leaves `conflict` and `skewed` untouched (never respawns); assert
  `poll_once()` has no respawn side effect.
- [x] 1.3 Add `DaemonState.conflict`; refactor `_failure_reason` → `_classify_exit(code)
  -> Health` (status `"conflict"` for the lock-tail, else `"down"`); route `start()`,
  `poll_once()`, and `_apply()` through it (`_apply` maps `conflict` → the state).
- [x] 1.4 Implement `supervise()` with capped exponential backoff (`base=1s`,
  `cap=30s`) and a rolling restart budget (`budget=5`, `window=60s`), reset on `up`;
  all timing on the injected `clock`. Make budget/window/backoff constructor params.
- [x] 1.5 `make check` green for the supervisor slice.

## 2. Menu-bar shell — surface conflict + drive supervise()

- [x] 2.1 Tests (`tests/test_menubar_state_view.py`): `conflict` renders a distinct
  glyph and a "another owner already holds this vault — quit it, then Restart" line;
  `restart_enabled` stays true for `conflict`.
- [x] 2.2 `state_view.py`: add the `conflict` glyph + status line; keep `conflict`
  in `_RESTARTABLE` (manual Restart allowed; auto-loop still won't).
- [x] 2.3 `menubar/app.py`: the poll timer calls `supervise()` instead of
  `poll_once()` (manual-verified; thin).

## 3. Layer 2 — LaunchAgent login item (core, GUI-free)

- [x] 3.1 Tests (`tests/test_owner_login_item.py`): `render_plist(...)` yields a plist
  with the instance-unique `Label`, `RunAtLoad`/`KeepAlive` true, `ProgramArguments`
  invoking `python -m a2kay.menubar.app` under an absolute `uv`, `EnvironmentVariables`
  carrying `A2KAY_VAULT`, and the log paths; `install`→`status`→`uninstall` round-trips
  against an injected `agents_dir` + fake `launchctl` runner (real launchd untouched).
- [x] 3.2 New `src/a2kay/owner_login_item.py`: pure `render_plist(...)`, plus
  `install/uninstall/status(agents_dir, run_launchctl, ...)`. Resolve `uv` absolute
  path via `shutil.which`. No `a2kay.menubar` import (subprocess string only).
- [x] 3.3 Wire the `owner-login-item install|uninstall|status` verb in `__main__`;
  test it in `tests/test_cli_verbs.py` (or the parity test) with the real dirs/runner
  injected.
- [x] 3.4 `menubar/app.py`: add a checkable "Start at login" item reflecting
  `status()` and toggling `install`/`uninstall` (manual-verified).

## 4. Boundaries, docs, and manual verification

- [x] 4.1 Confirm the import-linter "desktop shell stays optional" contract still
  passes (login-item + verb are core; no `menubar` import from the spine).
- [x] 4.2 `docs/shared-server.md`: add a "keep it always-on" section (login item +
  self-heal) and the restart/no-restart matrix.
- [x] 4.3 Manual: install the login item against the real checkout+vault, kill the
  serve child → confirm auto-respawn; start a second `serve` on the same vault →
  confirm `conflict` (no restart storm); `launchctl` unload cleans up.
- [x] 4.4 Full `make check` green (all contracts + the whole suite).
