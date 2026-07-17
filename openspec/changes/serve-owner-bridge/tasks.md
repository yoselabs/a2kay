# Tasks — serve-owner-bridge (8b: menu-bar supervisor)

The daemon substrate (serve http / token / status / version-skew) already ships and
is out of scope here. These tasks build the supervisor + shell + bundle on top of it.
Test-first per AGENTS.md §2; `make check` green at every step.

## 1. Supervisor core (deep, unit-tested)

- [x] 1.1 Write `test_owner_daemon.py` first: state-machine transitions on a **fake
      child** — `start()` success → `up`; spawn failure & `OwnerConflictError` →
      `down` with reason; child exit → `down`; health poll `up`→`down`; skew →
      `skewed`; `stop()` graceful-shutdown ordering; `restart()`. (8 tests)
- [x] 1.2 Implement `src/a2kay/owner_daemon.py`: `OwnerDaemon` supervising a child
      `a2kay serve --transport http` (configurable child command, default
      `sys.executable -m a2kay serve …`), with `start/stop/restart/poll_once/state`.
- [x] 1.3 Health + skew via the shipped path: reuse `net_transport.connect` + the
      instance token + `serve_version.check_attach_version`. No second health notion.
- [x] 1.4 `stop()` sends SIGTERM (graceful) so serve's lifespan runs Invariant-D
      teardown before exit; escalates to SIGKILL only if the child wedges Quit.

## 2. The attach-recipe generator (pure, golden-tested)

- [x] 2.1 Write the golden test: `mcp_json_snippet(instance, host, port)` → the exact
      `mcpServers.a2kay` http entry (url + `X-A2kay-Token`), token resolved via
      `resolve_server_token`.
- [x] 2.2 Implement the generator (shared by the CLI and the shell's "Copy snippet").

## 3. macOS menu-bar shell (thin, manual-verified)

- [x] 3.1 `menubar/` app: `rumps` status-bar app translating `OwnerDaemon.state` →
      icon, and menu clicks → supervisor calls. Menu: Quit, Restart, Copy .mcp.json
      snippet, Copy token, Open logs, vault/version/port line.
- [x] 3.2 Keep the shell logic-free (only state↔UI mapping); anything else goes to
      the supervisor + its tests.
- [x] 3.3 `rumps`/PyObjC as a **desktop-only extra**, not a core-wheel runtime dep;
      add the import-free-headless test asserting `serve` runs without it.

## 4. Packaging (dev build — ad-hoc, no notarization)

Amended from briefcase → a hand-rolled thin bundle: v1 distributes to a few dev
machines, so notarization (briefcase's whole value-add) is out of scope. See
design.md Decision 3 amendment.

- [x] 4.1 `packaging/macos/build_app.sh`: assemble the thin-launcher `.app` (option 1
      — an `LSUIElement` menu-bar app whose launcher `exec`s `uv run --project …
      --extra desktop python -m a2kay.menubar.app`; no runtime embed). `make app`.
- [x] 4.2 **Ad-hoc** codesign (`codesign -s -`) + verify; recipient does right-click →
      Open once (or `xattr -dr com.apple.quarantine`). Developer-ID notarize/staple
      documented as the upgrade path, not built (dev-only per user).
- [x] 4.3 `.dmg` for distribution (`build_app.sh --dmg`, via `hdiutil`).

## 5. Docs

- [x] 5.1 `docs/shared-server.md`: add a "run it as the app" section; make the
      "Copy .mcp.json snippet" output the canonical recipe (retire the hand-edit
      footgun). Fix the dangling `serve-local-owner-bridge` follow-on pointers.

## Deferred (named follow-ons, not this change)

- **Tokenless local loopback (backlog).** Make the agent-surface token **opt-in**:
  default tokenless when `host == 127.0.0.1` (drop the `.mcp.json` header + env var),
  auto-require only on a non-loopback bind, with a `--require-token` escape hatch. The
  loopback bind + `host_origin_protection` remain the always-on local boundary; the
  token is pure defense-in-depth against same-host processes. Remote exposure is the
  Google connector's surface, not this token. Touches `build_agent_http_app` (currently
  wraps `ServerTokenMiddleware` unconditionally) + the 401-without-token e2e tests.
- Auto-start with the OS (launchd / login item) — T4.
- Multi-vault management in one menu (v1 is one instance) — the menu is the future home.
- Remote mode (TLS/tailnet) — T1.
