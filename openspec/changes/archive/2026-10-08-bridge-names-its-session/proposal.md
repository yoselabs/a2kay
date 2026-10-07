## Why

mcp-feedback r4 §6: every MCP write in the vault was committed as `mcp:mcp <mcp-mcp@a2kay.invalid>`
(46 of the last 400 commits), so when an agent damaged something nobody could tell which session did
it. Cause: `a2kay bridge` connects to the server with the MCP library's default client name, `mcp`,
and opens a new server session for every request, so the session id changes on every call. The
session id was also never written to the commit. Bead a2kay-p0h0.74.

## What Changes

- The bridge sends `X-A2kay-Client` (the name its stdio client gave) and `X-A2kay-Session` (one id
  for the bridge's whole run) on every request.
- The principal resolver takes the client name and the session id from those headers when present.
- A commit made inside an MCP call carries an `A2kay-Session` trailer.

## Impact

- Specs: client-bridge, audit-log (new requirements).
- Code: `owner/bridge.py` (`build_proxy`), `services/audit_middleware.py`, `core/write_scope.py`,
  `transport/server_token.py`.
