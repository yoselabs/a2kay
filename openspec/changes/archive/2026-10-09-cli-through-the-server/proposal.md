## Why

While a server owns the vault, the CLI refuses every write. An owner or agent who edits the
ontology or constitution stops the server, writes, and starts it again; on 2026-10-08 that kept
it down for minutes and dropped every connected MCP session (ADR 0044: restarts are for
upgrades only). Agents with no MCP client (Pi) use the CLI, and with the server up they could
read only the last commit, at about 4 s a call, and could not write at all.

## What Changes

- The server serves every verb, CLI-only ones included, on a second MCP endpoint: loopback
  only, an ephemeral port, its own token (`cli.token`, 0600). The bound URL is written to
  `cli.url` in the instance's derived folder and removed at shutdown.
- A call arriving through that endpoint is made by principal `cli`, keyed by the endpoint, never
  by a name the client sends: an agent naming itself anything on `/mcp/` stays `mcp:<name>`.
- When a server owns the vault, `a2kay <router> <verb>` calls that verb through the endpoint and
  prints the result, reads and writes alike. A client newer than the server refuses and says
  to restart it. With no server, the CLI owns the vault for the one call, as before.
- The CLI builds its flags from the router classes, without opening the vault.
- **Removed:** the read-beside-the-owner mode (`build_components(reader=True)`, read-only store
  opens), the sync request file (`request_sync`, `take_sync_request`, `wait_for_sync`,
  `sync_request_path`). `a2kay sync` and the menu bar's "Sync now" call `admin sync` through
  the endpoint.

## Impact

- `serve.py`, `mcp/server.py`, `cli/verbs.py`, `transport/server_token.py`,
  `services/audit_middleware.py`, `core/call_context.py`, `app.py`, `services/history_sync.py`,
  `owner/daemon.py`, `menubar/app.py`, `core/layout.py`, stores' read-only opens.
- Specs: serve-single-owner, audit-log, owner-daemon-supervisor. ADR 0040 §9, ADR 0044.
