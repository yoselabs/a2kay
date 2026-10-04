## ADDED Requirements

### Requirement: The menu shows the vault and the inbox

The menu-bar model SHALL carry a line naming the vault folder the daemon serves and a line naming
the inbox folder (`A2KAY_INBOX_DIR`), or saying the inbox is off when none is set. Paths under the
home folder SHALL be shown with `~`. Picking either line SHALL open that folder in Finder.

#### Scenario: Vault and inbox shown

- **GIVEN** a daemon serving `~/Documents/Knowledge` with inbox `~/Documents/Drop/Inbox`
- **WHEN** the menu model is built
- **THEN** it carries `Vault: ~/Documents/Knowledge` and `Inbox: ~/Documents/Drop/Inbox`

#### Scenario: No inbox

- **GIVEN** no inbox folder is set
- **WHEN** the menu model is built
- **THEN** it carries `Inbox: off`

### Requirement: The menu shows which clients can reach a2kay

The menu-bar model SHALL carry one line per client — Claude Code, Claude Desktop, OpenCode — each
`✓ connected`, `not connected` or `not installed`. A client is installed when its program is
found: Claude Code's `claude` on `PATH` or in `~/.local/bin`; Claude Desktop's `Claude.app` in
`/Applications` or `~/Applications`; OpenCode's `opencode` on `PATH` or in `~/.opencode/bin`. It is
connected when its config has an `a2kay` server: `mcpServers` in `~/.claude.json` (user scope) for
Claude Code; `mcpServers` in Claude Desktop's `claude_desktop_config.json`; `mcp` in
`~/.config/opencode/opencode.json` for OpenCode. An unreadable config SHALL read as not connected.

#### Scenario: One client of each state

- **GIVEN** Claude Code installed with an `a2kay` entry, Claude Desktop installed without one,
  and no OpenCode
- **WHEN** the client lines are built
- **THEN** they read `Claude Code ✓ connected`, `Claude Desktop not connected`, `OpenCode not installed`

### Requirement: A stale server has its own line

When the daemon is `skewed` (the server runs older code than is installed), the menu-bar model
SHALL carry the line `Code changed since start — Restart to load`, keep the ⇡ glyph and enable
Restart; the status line SHALL NOT carry the skew reason. In every other state there SHALL be no
such line.

#### Scenario: Skewed

- **GIVEN** a `skewed` daemon
- **WHEN** the menu model is built
- **THEN** it carries the stale-server line and Restart is enabled
