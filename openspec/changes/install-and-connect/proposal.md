## Why

Getting a2kay into a Claude session today takes a cloned repo, `uv`, a hand-edited MCP entry and a
token in an environment variable that nothing sets. On the owner's own Mac the project-scoped entry
never connected, because `A2KAY_TOKEN` was never set anywhere. The Claude desktop Chat tab cannot
reach an HTTP server at all; it was wired by hand through a third-party Node relay (`mcp-remote`).
Someone installing a2kay should install one app, pick a vault folder, choose which Claude to
connect, and be done.

## What Changes

- **Install**: a2kay ships as a macOS app (menu bar). Packaging route is decided by a research
  task first (see Further Notes); this change specifies behaviour, not the packager.
- **First run**: the app asks one question, the vault folder. An empty folder is initialised; an
  existing vault opens as is. Start-at-login is on by default. The server starts.
- **Connect**: a menu `Connect ▸ Claude Code / Claude Desktop / Copy config for other apps`, each
  showing ✓ when connected, and `Disconnect` to undo. The same operations are CLI commands
  (`a2kay connect <client>`, `a2kay disconnect <client>`, `a2kay connections`).
  - Claude Code: registered at user scope with `claude mcp add`; the token header comes from a
    header helper that reads the token file on every connection, so no token is written to any
    config.
  - Claude Desktop: the app writes `a2kay.mcpb` (an MCP Bundle) and opens it; Desktop shows its own
    install dialog. The bundle holds a manifest only; its command is the installed app's
    `a2kay bridge`.
- **Bridge**: `a2kay bridge` relays MCP between stdio and the running server (FastMCP proxy). It
  opens no vault and holds no state, so any number of copies is safe. If the server is down it
  starts the app and waits for it. Replaces `mcp-remote`.
- **Agent guidance**: the server's connect-time instructions tell agents to use the a2kay tools and
  never edit vault files directly, so no user `CLAUDE.md` needs editing.
- **Token from the instance, not the working directory**: `a2kay token` and the header helper
  resolve the instance's token regardless of `cwd`.

## Capabilities

### New Capabilities
- `client-connect`: register, detect and remove a2kay in Claude Code and Claude Desktop (CLI and
  menu), including the header helper and the `.mcpb` manifest.
- `client-bridge`: the stdio relay to the running server, including start-on-demand.
- `first-run-setup`: the app's first launch, vault folder choice, init-or-open, start at login.

### Modified Capabilities
- `owner-login-item`: start at login defaults to on after first-run setup.

## User Stories

1. As a new user, I want to install a2kay as a normal macOS app, so that I need no terminal, no
   repo and no Python setup.
2. As a new user, I want the first launch to ask me only for a vault folder, so that I am running
   within a minute.
3. As a new user with an empty folder, I want a2kay to set the vault up for me, so that I do not
   need to know the layout.
4. As a user with an existing vault, I want to point the app at it and have it open as is, so that
   nothing in it is rewritten.
5. As a user, I want a2kay to start at login by default, so that my agents always find it.
6. As a user, I want a Connect menu that lists Claude Code and Claude Desktop, so that I can see
   what I can connect.
7. As a Claude Code user, I want one click to connect a2kay in every Claude Code session, so that
   I never edit `~/.claude.json`.
8. As a Claude Code user, I want the connection to keep working after the token file changes, so
   that I never re-connect by hand.
9. As a Claude desktop Chat user, I want one click that opens Desktop's own install dialog for
   a2kay, so that installing feels native.
10. As a user, I want each client marked ✓ when connected, so that I know the state at a glance.
11. As a user, I want Disconnect for each client, so that I can remove a2kay cleanly.
12. As a user of another MCP client, I want to copy a ready config, so that I can connect it
    myself.
13. As a user, I want my token never written into a client config, so that copying a config file
    does not leak access to my vault.
14. As a Claude Desktop user, I want the chat tools to work even if the a2kay app was not running,
    so that I do not need to remember to start it.
15. As a user, I want a clear message in Claude when a2kay cannot start, so that I know what to fix.
16. As a user, I want opening Desktop, Claude Code and many sessions at once to be safe, so that
    no two processes fight over my vault.
17. As a user, I want agents told to use the a2kay tools and not edit vault files, so that my
    vault stays valid without me writing instructions.
18. As a user who upgrades the app, I want the Desktop connection to keep working without
    reinstalling the bundle, so that upgrades are invisible.
19. As a user, I want the same actions available from the terminal, so that I can script them.
20. As a user without Claude Code installed, I want the Claude Code item disabled with a reason,
    so that a click never fails silently.
21. As a maintainer, I want the menu and the CLI to call one implementation, so that they cannot
    drift.

## Implementation Decisions

- **One server, many doors.** The menu-bar supervisor keeps the single `serve` process. Clients
  reach it two ways: Claude Code over HTTP (`claude mcp add --transport http`, user scope), Claude
  Desktop over stdio through `a2kay bridge`. Nothing a client starts may run `serve`; the
  single-owner lock would refuse it, and it would live only as long as that client.
- **Connections module** (new, owner layer): a deep module with `connect(client)`,
  `disconnect(client)`, `status() -> {client: connected|not_connected|unavailable(reason)}`. It
  hides how each client is registered: shelling out to `claude mcp`, writing and opening the
  `.mcpb`, detecting Desktop's installed extension. The menu and the CLI are thin callers. The
  existing attach recipe stays the single source of the URL, port and header name.
- **Claude Code registration**: `claude mcp add -s user --transport http a2kay <url>` plus a
  `headersHelper` pointing at the app's own `a2kay token --header-json`, which prints
  `{"X-A2kay-Token": "<token>"}`. Prototype on the owner's machine (a shell script doing the same)
  connected; the `${A2KAY_TOKEN}` entry did not, because the variable was unset.
- **Desktop bundle**: `manifest.json` only, server type `binary`, command = the installed app's
  executable with `bridge`. Untested whether Desktop accepts a command outside the bundle; the
  fallback is a single-file Python bridge with server type `uv`. Decided by a spike before build.
- **Bridge**: FastMCP proxy, stdio in, Streamable HTTP out to the loopback endpoint with the token
  header. On connection refused: launch the app, poll the endpoint with a bounded wait, then fail
  with a typed error naming what to do. No vault access, no lock.
- **Token resolution** depends on the instance, never on `cwd` (today `a2kay token` builds its
  layout from `Path.cwd()`).
- **Agent guidance** goes in the server instructions (ADR 0022 pitch), not in user files.
- **Packaging** is a research task with its own decision record; candidates: py2app, Briefcase, or
  a small launcher that installs a2kay with `uv` on first run. Signing and notarisation are in
  scope of that task, because an unsigned app is blocked by Gatekeeper.

## Testing Decisions

- Good tests drive the `a2kay` CLI and observe outside effects: what `claude mcp` was called with,
  what files appeared, what a real MCP client receives. They never assert on internal calls.
- **One seam: the `a2kay` CLI process.** `connect` / `disconnect` / `connections` / `bridge` /
  `token --header-json` are exercised as subprocesses. Claude Code is a fake `claude` executable
  on `PATH` that records its argv and keeps a JSON registry; Claude Desktop is a temp home whose
  extension folder the test inspects; the `.mcpb` is unzipped and its manifest checked. `open` is
  replaced by a recorder on `PATH`.
- **Bridge e2e**: a stdio MCP client → `a2kay bridge` → a real `serve` over HTTP, listing tools and
  calling one read verb; a second case with the server down asserts the start request and the
  typed error after the wait. Prior art: `test_owner_bridge_e2e.py`, `test_serve_stdio_e2e.py`,
  `test_serve_shared_e2e.py`.
- Menu items are checked only for wiring to the connections module, as in
  `test_menubar_state_view.py` and `test_menubar_worker.py`; rumps itself is not tested.
- First-run setup is tested through its non-UI core (folder → init or open → login item on), with
  prior art in `test_init_only.py`, `test_owner_login_item.py`.
- **Acceptance is the user's experience, end to end, on a clean Mac.** A fresh macOS VM (Tart, on
  Apple Silicon; tool choice untested) with Claude Code and Claude Desktop installed and no a2kay
  trace. The run: open the DMG, drag the app, first launch, choose an empty folder, click
  `Connect ▸ Claude Code`, then `claude -p` in a new folder calls an a2kay tool and gets an answer;
  click `Connect ▸ Claude Desktop`, accept Desktop's install dialog, the bundle shows as enabled.
  Clicks go through macOS accessibility (System Events) from a script, so the run repeats per
  release. It is slow and lives outside `make check`, as a release gate.
- **The owner walks the same run by hand** in that VM before the change is archived, following a
  written checklist of what he should see at each step; anything that needed a terminal, a
  config file or a second try is a defect.

## Out of Scope

- Public HTTPS, OAuth, and claude.ai custom connectors: those are reached from Anthropic's cloud
  and would expose the vault to the internet.
- Clients other than Claude Code and Claude Desktop beyond "copy config".
- Windows and Linux installers.
- Auto-update of the app (Sparkle or similar); a later change.
- Multiple vaults/instances in the Connect menu; the default instance only.
- Blocking raw file edits in clients (the owner's `permissions.deny` rule is a personal setting).

## Further Notes

- Today's owner setup is the prototype: `~/.local/bin/a2kay-mcp-headers` (header helper) and
  `~/.local/bin/a2kay-mcp-stdio` (`mcp-remote` relay). This change replaces both.
- Claude Desktop starts one copy of each bundle when it opens and shares it across chats
  (as documented; not measured here). The bridge being stateless makes the count irrelevant.
- Sources: Anthropic, "Desktop Extensions" (engineering blog); MCPB docs on claude.com;
  Claude support, "Get started with custom connectors using remote MCP".

## Impact

- New: connections module (owner layer), `bridge`, `connect`, `disconnect`, `connections`
  commands, `token --header-json`, first-run setup.
- Changed: menu bar (Connect submenu replaces "Copy .mcp.json snippet" / "Copy token"),
  `a2kay token` resolution, server instructions text.
- Dependencies: none new for Claude Code; FastMCP proxy (already a dependency) for the bridge.
  Packaging tool per the research task.
