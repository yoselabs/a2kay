## Why

Architecture review candidate 3. The layer contract names five layers, but the code has a
sixth above `app` that it does not name — the processes and surfaces that start a2kay or
drive its verbs: `serve`, `__main__`, `cli`, `jobsdk`, the MCP surface, the desktop
supervisor. Because it has no name, two exceptions survive in the contract
(`services.jobs.ctx → routers.*`, `jobsdk → app`), a service imports an entrypoint
(`runner → jobsdk`, for one string), and two packages mix levels: `mcp/` holds both the MCP
surface (which imports `app`) and transport primitives a service uses; `owner/` holds both
the desktop supervisor and the server-token middleware and version identity that `serve`
and the MCP surface use.

## What Changes

- **An entrypoint layer**, above `app`: `serve`, `__main__`, `cli`, `jobsdk`, `mcp` (surface
  only), `owner` (desktop supervisor only), `menubar`, and the bundled job files.
- **`a2kay.transport`**, a sibling of `wire` below `services`: ASGI types, the MCP endpoint
  (path, connect, serve), lease-token auth, server-token middleware, version identity —
  moved out of `mcp/` and `owner/`.
- **`a2kay.jobsdk` becomes a package**: the job subprocess entry, and the job context moved
  from `services/jobs/ctx.py`. A job author imports `from a2kay.jobsdk import JobCtx`.
- **`services/jobs/protocol.py`** holds the result marker and the two spoke env names.
- The contract states six layers and carries no exceptions.

## Capabilities

### Modified Capabilities

- `layer-contract`: six layers, no exceptions.

## Impact

- The job-author import path changes. Bundled jobs are updated; vault copies import it
  only under `TYPE_CHECKING`, so they still run, and a2kay-e2l re-installs them.
- No wire change.
