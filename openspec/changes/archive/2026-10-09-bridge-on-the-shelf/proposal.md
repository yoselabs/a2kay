## Why

The relay inside `a2kay bridge` (headers per request, a fresh server session per call, waiting out
a restart) is generic. The owner asked for it on the shelf, wrapping a third-party proxy, with
`a2kay bridge` kept as the command. Claude Desktop's Chat tab still needs it: its connectors run in
Anthropic's cloud and cannot reach 127.0.0.1, and its config takes no URL.

## What Changes

- `a2kay bridge` relays through the shelf's `mcp-bridge` (v0.1.0, a wrapper on FastMCP's proxy).
  a2kay keeps the token, the launchd start and the session and client naming. Behaviour unchanged.
- `httpx` is no longer a direct dependency.

## Impact

- `owner/bridge.py`, `pyproject.toml`.
