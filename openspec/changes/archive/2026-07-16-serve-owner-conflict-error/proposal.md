## Why

a2kay serves one instance from a per-session **stdio subprocess** (each Claude Code
session spawns its own `a2kay serve --transport stdio`). All sessions on one vault point
at the same five DuckDB sidecars, and DuckDB takes a **process-exclusive OS lock** on a
read-write database file (one writer XOR many readers, never two writers). Every verb
writes (the audit log writes on **every** call, `@audited`), so there are no pure-read
sessions and read-only connections cannot help.

The consequence: the **second** session's `a2kay` fails to acquire the DuckDB lock at
boot, raises an unhandled exception, and Claude Code renders it as an opaque JSON-RPC
`-32000`. The user cannot tell an expected single-writer limitation from a crash, a
config error, or — worst — data corruption.

This change does **not** enable multi-session (that is the local-owner bridge, tracked in
`serve-local-owner-bridge`, and lands after the a2kit → FastMCP-helpers sunset). It is a
**legibility-only stopgap**: turn the mystery `-32000` into an honest, expected message so
single-session-only is a *known limitation*, not a scary failure, while the real fix waits.

It is deliberately small and deliberately throwaway: when the bridge lands, boot becomes
*connect-or-start* (an existing owner is **proxied**, not refused), and this refuse path is
replaced. Accepted as the cost of the "sunset first, bridge after" sequencing.

## What Changes

- At serve boot, **catch the DuckDB lock-acquisition failure specifically** (the store
  cannot open its writer connection because another process holds the file lock) and
  **exit with a clear, human-readable message** instead of an unhandled exception —
  e.g. *"a2kay is already serving this vault in another session; only one session at a
  time until multi-session (local-owner) lands."*
- The message SHALL name the vault/instance so the user knows *which* KB is affected.
- The failure SHALL be distinguishable from unrelated startup errors: only a genuine
  **lock-held** condition triggers the friendly message; any other boot failure keeps
  its real error.
- No behavior change for the single-session happy path.

## Capabilities

### New Capabilities
- `serve-single-owner`: the invariant that at most one process owns an instance's
  writable derived state at a time. This change adds only the **conflict-detection +
  clear-refusal** requirement; the connect-or-start / proxy behavior that makes the
  invariant *usable* by many sessions is added later by `serve-local-owner-bridge`.

## Impact

- Affected: the serve boot path / store construction (`app.py` wiring, the DuckDB
  sidecar open via `duckdb_sidecar.connect`). Scope is one try/except-and-exit at the
  point the first store opens.
- No schema, no ontology, no MCP-surface change. No new dependency.
- Superseded (not extended) by `serve-local-owner-bridge`: the refuse path becomes a
  proxy path once the bridge exists.
