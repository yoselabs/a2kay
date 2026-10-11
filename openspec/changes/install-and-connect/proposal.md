## Why

Getting a2kay into a Claude session today takes a cloned repo, `uv`, a hand-edited MCP entry and a
token in an environment variable that nothing sets. On the owner's own Mac the project-scoped entry
never connected, because `A2KAY_TOKEN` was never set anywhere. The Claude desktop Chat tab cannot
reach an HTTP server at all; it was wired by hand through a third-party Node relay (`mcp-remote`).
Someone installing a2kay should install one app, pick a vault folder, choose which Claude to
connect, and be done.

## What Changes

- **Install**: `uv tool install "a2kay[desktop] @ git+https://github.com/yoselabs/a2kay"` while
  the repo is private (a PyPI name later); `--editable <checkout>` for development. Either gives a
  fixed `~/.local/bin/a2kay`. No macOS app bundle, so no signing or notarisation.
- **Setup**: `a2kay setup` asks one question, the vault folder. An empty folder is initialised;
  an existing vault opens as is. It installs the login item (the menu bar under the installed
  interpreter, archived change `login-item-runs-installed-a2kay`), waits for the server, then
  offers to connect Claude Code and Claude Desktop. Re-running it is safe.
- **Connect**: `a2kay setup` runs the connect steps; afterwards a menu `Connect ▸ Claude Code / Claude Desktop / OpenCode / Copy config for other apps`, each
  showing ✓ when connected, and `Disconnect` to undo. The same operations are CLI commands
  (`a2kay connect <client>`, `a2kay disconnect <client>`, `a2kay connections`).
  - Claude Code: registered at user scope with `claude mcp add`; the token header comes from a
    header helper that reads the token file on every connection, so no token is written to any
    config.
  - Claude Desktop: the app writes `a2kay.mcpb` (an MCP Bundle) and opens it; Desktop shows its own
    install dialog. The bundle holds a manifest only; its command is the installed app's
    `a2kay bridge`.
- **Menu shows where a2kay is**: the top of the menu-bar menu lists the vault path, the inbox
  folder path (or "not set"), a line only when the server runs older code than is installed
  ("Code changed — Restart to load"), the history state, and one row per client: Claude Code,
  Claude Desktop, OpenCode, each `✓ connected`, `not connected` (click connects) or
  `not installed`. Paths open in Finder on click. Detection: Claude Code = `claude` on `PATH`
  and an `a2kay` entry at user scope; Claude Desktop = the app in `/Applications` and its a2kay
  extension or config entry; OpenCode = `opencode` on `PATH` and an `a2kay` entry under `mcp` in
  its config. No connected-session count: the server cannot tell a closed client from a crashed
  one, so the number would drift upward.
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
- `setup-command`: `a2kay setup`: vault folder choice, init-or-open, login item, connect.

### Modified Capabilities
- `owner-login-item`: `a2kay setup` installs it; no other change (the interpreter and `PATH` change is archived).

## User Stories

1. As a new user, I want to install a2kay with one `uv tool install` line, so that I need no
   checkout and no manual Python setup.
2. As a new user, I want `a2kay setup` to ask me only for a vault folder, so that I am running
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
- **Distribution** is a `uv tool` install, the way comparable local MCP servers ship (Serena,
  Basic Memory: `uv`/`uvx`; Desktop Commander: a `setup` command that writes client config). A
  path inside `uvx`'s cache is never written to the login item, because cache cleaning deletes it.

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
- `a2kay setup` is tested as a subprocess with answers on stdin, a temp home, a fake
  `launchctl` and a fake `claude`; prior art in `test_init_only.py`, `test_owner_login_item.py`.
- **Acceptance is the user's experience, end to end, on a clean account.** A new macOS user
  account with Claude Code and Claude Desktop and no a2kay trace. The run: the `uv tool install`
  line, `a2kay setup`, choose an empty folder, accept both connects; then `claude -p` in a new
  folder calls an a2kay tool and gets an answer, and Desktop lists a2kay as enabled. Scripted as
  far as the terminal goes; Desktop's install dialog is the one click. A release gate outside
  `just check`.
- **The owner walks the same run by hand** in that account before the change is archived,
  following a written checklist of what he should see at each step; anything that needed a
  config file or a second try is a defect.

## Out of Scope

- A macOS `.app` bundle, DMG, signing and notarisation.
- Public HTTPS, OAuth, and claude.ai custom connectors: those are reached from Anthropic's cloud
  and would expose the vault to the internet.
- Clients other than Claude Code, Claude Desktop and OpenCode beyond "copy config".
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

- New: connections module (owner layer), `setup`, `bridge`, `connect`, `disconnect`,
  `connections` commands, `token --header-json`.
- Changed: menu bar (Connect submenu replaces "Copy .mcp.json snippet" / "Copy token"),
  `a2kay token` resolution, server instructions text.
- Dependencies: none new for Claude Code; FastMCP proxy (already a dependency) for the bridge.

