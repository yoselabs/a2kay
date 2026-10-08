## Why

Removing `update.unset` froze every agent already connected: its client had cached the old
schema, sent `unset` on every call, and got pydantic's "Unexpected keyword argument" with no
next step (a2kay-a7sw). `intro.max_entities_per_section` did the same earlier. The owner ruled out
accepting removed arguments, and asked for the fix to live in the shelf, generic for any MCP server.

## What Changes

- a2kay's own `ArgumentErrorMiddleware` is replaced by the shelf's `mcp-arg-errors` (v0.1.0).
- New code `unknown_argument`: a call names an argument the tool does not have. Its hint tells the
  agent to reconnect the MCP server (`/mcp`) to refresh the tool list. Other argument faults stay
  `invalid_argument`.

## Impact

- `mcp/server.py`, `core/typed_errors.py`, the error catalogue, `pyproject.toml`.
