## Why

`a2kay-discovery` shipped the `intro` handshake, but the connect-time nudge that tells a cold agent to *call* `intro` was deferred (ADR 0015 listed it as a `build_mcp_server(...)` workaround). Today the App sets no MCP `instructions`, so an agent gets a perfect discovery verb but is never advised, at connect time, to use it first. a2kit now exposes a native `mcp.instructions` knob, so the workaround is obsolete and this is a small wiring change.

## What Changes

- Populate the MCP server's advisory `instructions` field with a concise (~250 char) "call `intro` first" pitch, so MCP clients that surface `server.instructions` orient the agent at connect time before any read/write.
- Source the pitch from a module-level constant (deterministic, build-time, no file read), passed into the a2kit App via `config=A2kitConfig(mcp=McpConfig(instructions=...))` in `app_from_components`.
- Honor a2kit's env-beats-code rule (ADR 0022): if `A2KIT_MCP__INSTRUCTIONS` is set in the environment, that wins and a2kay does not clobber it (only set the constant when the loaded config left `instructions` unset).
- Keep the nudge strictly **best-effort and additive**: discovery MUST still work fully without it (the existing "intro is self-orienting via its own tool description" requirement stays load-bearing; `server.instructions` is advisory and not all clients honor it).
- Decouple from `.a2kay/prompt.md`: that file remains the source of the `intro` `copilot` section (full, possibly long KB conventions); the connect pitch is a separate short constant. Correct the misleading `_PROMPT_STUB` seed comment in `layout.py` to point at the copilot section, not server-instructions.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `discovery-handshake`: ADD a requirement that a2kay populates the MCP `server.instructions` field with a concise connect-time pitch advising agents to call `intro` first, env-overridable and best-effort, without weakening the existing "discovery does not require server.instructions" guarantee.

## Impact

- `src/a2kay/app.py` — `app_from_components` constructs `A2kitConfig` (env-aware), sets `mcp.instructions` from the constant only when unset, passes `config=` into the `_Kay` App.
- `src/a2kay/core/layout.py` — correct the `_PROMPT_STUB` seed comment (it feeds the `copilot` section, not server-instructions).
- New module-level constant for the pitch (likely in `app.py` or a small `discovery` constant).
- Depends on a2kit `McpConfig.instructions` (already shipped in the vendored a2kit). No new third-party deps.
- No change to `intro`, `MetaRouter`, or `services/discovery.py` behavior; this only adds the connect-time advisory.
