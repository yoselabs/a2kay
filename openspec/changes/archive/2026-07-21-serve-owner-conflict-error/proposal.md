## Why

`serve-owner-bridge` shipped a menu-bar supervisor over the shared `a2kay serve
--transport http` daemon. In real use it exposed the gap it explicitly deferred
(that proposal's "Out of scope: auto-start with the OS — T4"): **the owner is not
self-healing.**

Observed incident: with many Claude Code sessions pointed at the one loopback
daemon (the correct, working config — proven here: 3 concurrent sessions attach
cleanly, distinct session-ids, no errors), a session's `/mcp` reconnect returned an
opaque `-32000`. Root cause was **not** a concurrency limit — the daemon had simply
**died** (killed by app-quit / sleep / logout; its log ends mid-run) and nothing
brought it back. Two structural holes made a transient death permanent:

- **The supervisor never auto-restarts a dead child.** `OwnerDaemon.poll_once()`
  detects the exited child and settles `down`, but recovery requires a human to
  notice the ⚠ menu glyph and click **Restart**. Heads-down in a session, you never
  see it — you just hit `-32000`.
- **Nothing keeps the supervisor itself alive.** There is no login item, so after a
  reboot/logout (or if the app was never launched) there is no owner at all, and
  every session's reconnect fails until someone manually opens `a2kay.app`.

The fix is to make the owner **self-healing on both layers** while keeping the two
failures that a restart *cannot* fix — an owner-conflict (another process holds the
single-writer lock) and a version-skew (the checkout moved past the running server)
— as **legible terminal states that never restart-loop.**

## What Changes

- **Layer 1 — auto-restart a crashed child (supervisor core).** Add a
  `supervise()` step to `a2kay.owner_daemon` that, on a child that exited for a
  **recoverable** reason, respawns it with capped exponential backoff (a bounded
  number of restarts inside a rolling window; on exhausting the budget it settles
  `down` with a "restart budget exhausted" reason rather than storming). Owner-
  conflict and version-skew are excluded from restart. The menu-bar timer calls
  `supervise()` instead of `poll_once()`; the GUI stays a thin face.
- **Owner-conflict becomes a first-class terminal state.** Promote the conflict that
  `_failure_reason` already text-detects into an explicit, non-restarting state
  (a `conflict` `DaemonState`) so the supervisor never respawns into a lock it
  cannot win, and the menu/`a2kay status` say plainly "another owner already holds
  this vault — quit it first." Skew already behaves this way (`skewed`, no restart).
- **Layer 2 — a LaunchAgent login item (the deferred T4).** A per-user
  `~/Library/LaunchAgents/<label>.plist` with `RunAtLoad` + `KeepAlive` so the
  supervisor starts at login and macOS relaunches it if it dies. Install/uninstall
  is a first-party CLI verb (`a2kay owner-login-item install|uninstall|status`,
  GUI-free and unit-testable) that renders/writes/loads the plist; the menu-bar app
  gains a "Start at login" toggle that calls it.
- **Docs.** `docs/shared-server.md` gains a "keep it always-on" section (login item
  + self-heal behavior) and states the restart/no-restart matrix.

Out of scope (unchanged): multi-vault management in one menu, remote mode
(TLS/tailnet), and notarization of the bundle. The plist targets the already-built
dev `.app` / the checkout's menubar entry point; it does not require a store build.

## Impact

- Changed: `src/a2kay/owner_daemon.py` (add `supervise()` + backoff bookkeeping +
  `conflict` state), `src/a2kay/menubar/app.py` (timer → `supervise()`, "Start at
  login" item), `src/a2kay/menubar/state_view.py` (glyph/line for `conflict`).
- New: `src/a2kay/owner_login_item.py` (plist render + install/uninstall/status,
  GUI-free) + a CLI verb wired in `__main__`; tests for both new surfaces and the
  restart/backoff/terminal-state logic (fake child + injected clock, no real server).
- Changed: `docs/shared-server.md`.
- No change to the serve/token/status/version substrate — this composes it. Risk is
  concentrated in the backoff state machine (unit-tested on a fake child) and the
  plist lifecycle (unit-tested by rendering + a temp `LaunchAgents` dir); the
  import-linter "desktop shell stays optional" contract is preserved (the login-item
  module and CLI verb are core, GUI-free).
