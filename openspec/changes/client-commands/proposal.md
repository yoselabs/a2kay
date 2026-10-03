## Why

Claude Code reaches the shared server with a token header, and Claude Desktop's Chat tab can only
start a local program that speaks MCP over stdio. On the owner's Mac both were wired with
hand-made scripts: one prints the header from the token file, the other relays stdio to the server
through a third-party Node tool (`mcp-remote`). These are the first two commands of
`install-and-connect`.

## What Changes

- `a2kay token --header-json` prints `{"X-A2kay-Token": "<token>"}`, the shape Claude Code's
  `headersHelper` expects, so a client config names a command and never holds the token.
- `a2kay bridge` relays MCP between stdio and the running server: the tools a client sees are the
  server's. It opens no vault and holds no lock, so any number of copies may run. When the server
  is down it asks launchd to start the login item, waits for the server, and when it does not come
  up exits with a message naming what to do.
- `token` and `bridge` take `--instance`; neither depends on the working directory's vault.

## Capabilities

### New Capabilities
- `client-bridge`: `a2kay bridge` and `a2kay token --header-json`.

### Modified Capabilities

## Impact

- New `owner/bridge.py`; CLI routing in `__main__`.
- Owner machine: `~/.claude.json` `headersHelper` and the Claude Desktop config switch to these
  commands; `~/.local/bin/a2kay-mcp-headers` and `a2kay-mcp-stdio` are deleted.
