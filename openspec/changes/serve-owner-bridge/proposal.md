## Why

The **shared-server mechanism already ships.** `serve-owner-conflict-error`
delivered the whole single-owner path: `a2kay serve --transport http` owns the
DuckDB sidecars, many Claude Code sessions attach over loopback HTTP gated by a
stable per-instance token, `a2kay status` turns a down server's opaque `-32000`
into a legible "start one with …", and `serve_version` refuses a stale server on
proven-newer client code. It is proven end-to-end (`test_owner_bridge_e2e`,
`test_serve_shared_e2e`, `test_owner_bridge_cli`, `test_serve_version_skew`) and
documented (`docs/shared-server.md`).

What is missing is **ergonomics of ownership**, and it is the friction that keeps
people on the colliding stdio recipe:

- **You must remember to start it, in a terminal you keep alive.** A human-owned
  daemon with no visible handle is easy to forget-to-start (→ the `-32000` a new
  session shows) and easy to leave orphaned.
- **Nothing surfaces its state.** "Is it up? which vault? which version? do I need
  to restart after that `git pull`?" all require running `a2kay status` by hand.
- **The `.mcp.json` swap is manual and easy to get subtly wrong** (token in the
  env, http vs stdio, the port).

`docs/shared-server.md` already names the fix as a follow-on ("or the tray app
once it ships") — this is that app. It is deliberately a **thin supervisor over
the shipped daemon**, not new core: launching the app *is* starting the one owner;
Quit *is* the clean Invariant-D teardown; the icon is the missing status surface.

## What Changes

- **A supervised-daemon core (`a2kay.owner_daemon`, testable Python).** A process
  supervisor that spawns `a2kay serve --transport http` as a **child** (never
  in-process — a DuckDB owner-conflict or crash must leave the supervisor alive to
  report it), polls its health via the existing `a2kay status` path, and exposes a
  small state machine (`starting → up → down/skewed → stopping`) plus `start()`,
  `stop()` (graceful child shutdown → teardown), and `restart()`. This is the deep
  module; it has no GUI dependency and is unit-tested.
- **A macOS menu-bar shell (`a2kay-menubar`, thin, manual-verified).** A `rumps`
  status-bar app that drives the supervisor: an icon reflecting the state-machine
  state, and a menu — **Quit** (stop the child, clean teardown), **Restart** (for
  version skew), **Copy .mcp.json snippet** (the exact http+token entry for this
  instance), **Copy token**, **Open logs**, and the vault/version/port line.
- **Packaging via `briefcase` (BeeWare).** Produce a signed, notarized `.app`
  (and `.dmg`) so Gatekeeper opens it without the right-click dance. Codesigning +
  notarization is the real yak-shaving and is scoped explicitly.
- **One doc + recipe polish.** `docs/shared-server.md` gains a "run it as the app"
  section; the "Copy .mcp.json snippet" output is the canonical recipe so the
  manual-edit footgun goes away.

Out of scope (named follow-ons, unchanged): **auto-start with the OS** (launchd /
login item — T4), **multi-vault management** in one menu (the app targets one
instance for v1; the menu is the natural future home for a vault list), and
**remote mode** (TLS/tailnet — T1). The stdio single-session recipe stays as the
legacy default.

## Impact

- New: `src/a2kay/owner_daemon.py` + tests; a `menubar/` app package (rumps +
  briefcase config); `pyproject`/tooling for the bundle (kept out of the core
  wheel's runtime deps — `rumps` is a desktop-only extra).
- Changed: `docs/shared-server.md` (app section + canonical snippet).
- No change to the serve/token/status/version substrate — this composes it.
- Risk concentrated in **packaging** (notarization, bundling the duckdb/fastmcp
  runtime into a `.app`), not in a2kay's core; the supervisor logic is testable
  without ever building the bundle.
