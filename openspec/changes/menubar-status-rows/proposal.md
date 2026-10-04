## Why

The menu bar shows the daemon's state and history alerts, but not where a2kay is: which vault it
serves, which folder it takes files from, and which Claude apps can reach it. The owner had to ask
in chat. And the "server is older than the code" arrow (⇡) fired after every commit, including
commits that only touch docs, specs or the issue tracker, because the build identity counted every
commit in the repository (bead a2kay-c26).

## What Changes

- The menu lists the vault folder and the inbox folder (or "Inbox: off"); clicking either opens it
  in Finder.
- The menu lists Claude Code, Claude Desktop and OpenCode, each `✓ connected`, `not connected` or
  `not installed`.
- A stale server gets its own line, "Code changed since start — Restart to load", instead of a
  suffix on the status line.
- The build identity counts only commits that change a2kay's own source, so a docs-only commit no
  longer makes the running server stale.

## Capabilities

### New Capabilities

### Modified Capabilities
- `owner-daemon-supervisor`: the menu shows the vault, the inbox, each client and a stale-server line.
- `serve-single-owner`: the version a client compares moves only with a2kay's source.

## Impact

- New `owner/clients.py` (client detection); `menubar/state_view.py`, `menubar/app.py`;
  `transport/version.py`.
