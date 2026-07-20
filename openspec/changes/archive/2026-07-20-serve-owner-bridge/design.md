# Design — the owner-daemon supervisor + macOS menu-bar app

## The one idea

Everything the shared server needs already exists as a **CLI daemon**
(`a2kay serve --transport http`). This change adds nothing to that substrate; it
adds a **supervisor** that owns the daemon's *lifecycle* and a **GUI shell** that
makes the supervisor's state visible. The layering is strict:

```
menu-bar shell (rumps)      ← thin, GUI-only, manual-verified
        │ drives
owner-daemon supervisor     ← DEEP, pure-Python, unit-tested
        │ spawns + watches (subprocess)
a2kay serve --transport http  ← the SHIPPED daemon (unchanged)
        │ loopback HTTP + token
   N Claude Code sessions attach
```

The supervisor is the product; the shell is a face. Two consequences drive the
whole design: the supervisor must be testable **without a GUI**, and a core crash
must **not** take down the thing that reports the crash.

## Decision 1 — subprocess, not in-process

The supervisor spawns `a2kay serve` as a **child process** and never imports/runs
serve in its own process.

- *Why:* the DuckDB lock is inter-process; the whole point is that exactly one
  process owns it. If the supervisor hosted serve in-process and hit an
  `OwnerConflictError` (another owner already up) or any crash, the UI would die
  with it — precisely when you need the icon to say "🔴 down, click Restart". A
  child keeps the supervisor alive as an independent watcher.
- *Health:* the supervisor reuses the **shipped `a2kay status` path**
  (`net_transport.connect` + the token + `serve_version.check_attach_version`) to
  poll the child, so "up / down / version-skewed" is decided by the same code a
  human's `a2kay status` uses — no second, drifting health notion.

## Decision 2 — `rumps` shell, not native Swift

- `rumps` is a tiny pure-Python `NSStatusItem` wrapper (icon + menu + Quit in tens
  of lines). a2kay is Python-first and solo-maintained; a Swift shell is a second
  toolchain for no capability gain here.
- The shell holds **no logic** beyond translating supervisor state → icon/menu and
  menu clicks → supervisor calls. If it ever grows logic, that logic belongs in the
  supervisor (and its tests), not the shell.

## Decision 3 — `briefcase` for the bundle

- `briefcase` (BeeWare) is purpose-built to turn a Python app into a signed,
  notarized macOS `.app`/`.dmg`. It handles the runtime embedding and the
  codesign/notarize/staple flow that Gatekeeper requires.
- **The honest risk lives here.** The `.app` must embed the Python runtime plus
  a2kay's heavy deps (duckdb, fastmcp, and — if the bundled daemon does ingestion —
  docling/embeddings). Options to de-risk, in order of preference:
  1. **Bundle the shell + supervisor only; call the user's existing `uv`-managed
     `a2kay`** as the child (the supervisor shells out to the same
     `uv run --project … a2kay serve` the CLI recipe uses). The `.app` stays small;
     the heavy runtime is the dev checkout, not the bundle. Best fit while a2kay is
     a moving dev target.
  2. Fully self-contained `.app` embedding a2kay — heavier, but a real "install and
     run" artifact for non-dev users. Defer until the runtime stabilizes.
  v1 takes option (1): the supervisor's child command is configurable and defaults
  to the `uv run` form, so the bundle is a thin launcher, not a 1GB blob.

  **Amendment (v1 build, dev-only distribution).** `briefcase` was chosen for the
  codesign/notarize/staple flow Gatekeeper wants — but v1 explicitly does **not**
  notarize (dev distribution to a few trusted machines). With notarization off,
  briefcase earns nothing over a hand-rolled bundle, so v1 ships
  `packaging/macos/build_app.sh`: it assembles the thin-launcher `.app` (an
  `LSUIElement` menu-bar app whose launcher `exec`s `uv run --project … --extra
  desktop python -m a2kay.menubar.app`), **ad-hoc** signs it (`codesign -s -`), and
  wraps it in a `.dmg` (`hdiutil`). Recipient cost: right-click → Open once (or
  `xattr -dr com.apple.quarantine`), plus the checkout + uv the launcher shells to.
  The `briefcase` + Developer-ID notarization path stays the documented upgrade for
  when distribution outgrows dev hand-off (one $99 account, not several).

## Decision 4 — one instance per app (v1)

The app targets **one instance** (default vault, one port). a2kay is multi-instance,
and the menu bar is the obvious future home for a vault list, but v1 avoids the
port-allocation / multi-child bookkeeping. The instance + port are configuration.

## The supervisor state machine

```
        start()
  idle ─────────▶ starting ──(status: up)──▶ up
    ▲               │                         │
    │           (spawn fails /               │ status poll:
    │            owner-conflict)             │  skew? ─▶ skewed ──restart()─┐
    │               ▼                         │  down? ─▶ down ─────────────┤
    └──── stopping ◀── stop() ◀───────────────┴─────────────────────────────┘
```

- `starting`: child spawned; poll `status` until `up` or a spawn/owner-conflict
  failure (→ `down` with the reason surfaced, e.g. "another owner already holds the
  vault").
- `up`: periodic `status` poll keeps the icon honest; a `ServerVersionSkewError`
  from the poll moves to `skewed` (the child is fine, but *this checkout* is newer —
  offer Restart, never auto-restart a server other sessions may be attached to).
- `stop()` / Quit: send the child a graceful signal so serve's lifespan runs
  **Invariant-D teardown** (services + spoke down, then DuckDB handles closed) before
  the process exits; then the supervisor goes `idle`.

## What is testable without a GUI

Everything in the supervisor: state transitions on a fake child (spawn success,
spawn failure/owner-conflict, health up→down, skew detection, graceful stop
ordering). The `.mcp.json` snippet generator (exact http+token entry for an
instance) is a pure function with a golden test. The rumps shell and the briefcase
bundle are the only manual-verified pieces — kept as thin as possible so that
"manual-verified" covers as little as possible.

## Why this respects the philosophy

The supervisor is a **deep module** (simple surface — `start/stop/restart/state` —
over real process-supervision + health-poll + teardown-ordering guts) that lets the
rest of a2kay, and the human, **stop caring** how the daemon is kept alive. It is
extraction by *simplification*, at n=1: it does not belong on the shelf (it is
a2kay-specific: it knows `a2kay serve`, the token, the skew check), so it stays an
in-repo module. The shell/bundle are pure product surface, not substrate.
