# ADR 0044 — Restarts are rare, and clients reconnect

**Date:** 2026-10-09
**Status:** Accepted (Alex, 2026-10-08/09, after a2kay-p0h0.5 and a research pass on MCP reconnects).
**Y-statement:** In the context of agents losing their a2kay connection on every server restart (a2kay-p0h0.5), facing MCP's session model, in which a Streamable HTTP session lives in the server's memory and dies with it, we decided **to accept that a restart ends every session and to rely on the client to reconnect, keeping restarts rare (upgrades only) and short (under 15 s)**, and **to give Claude Code the server token as a fixed header rather than a helper program** — accepting that an outage longer than the client's retry window, or a session opened while the server is down, needs a manual `/mcp`.

## Context

- MCP spec 2025-06-18, Streamable HTTP: a server that ends a session MUST answer that session id with 404, and a client that gets 404 MUST start a new session. A dropped connection is the client's to retry.
- Claude Code reconnects a dropped HTTP server itself: five attempts with doubling delays, about 24 s, then the server shows as failed and `/mcp` reconnects it. A server that is down when a session starts is retried three times and then stays failed for that session (anthropics/claude-code #90494, #81042, open).
- Claude Code's own logs, 2026-10-08 (UTC): at 17:20 a 7 s restart reconnected on the third attempt. At 17:44 the restart overlapped a reinstall of a2kay; `a2kay token --header-json`, which Claude Code ran before each attempt, did not answer, and the client gave up after 24 s.
- A warm restart answers again in 4.7 s.
- The restarts that broke sessions on 2026-10-08 were not upgrades. CLI writes needed the server stopped, so a session of CLI writes took the server down for minutes at a time.
- The bridge (`a2kay bridge`) opens a server session per request, so it survives a restart, and since 41d5eac it holds a call for up to 60 s while the server comes back. It needs a2kay installed on the client's machine.
- The newest MCP draft (2026-07-28) removes sessions from Streamable HTTP.

## Decision

1. **A restart ends every MCP session, and that is accepted.** Clients reconnect as the spec asks. a2kay does not hold sessions across a restart and does not hide restarts from HTTP clients.
2. **Restarts are rare and short.** The server restarts for an upgrade, not for a write: a CLI write goes through the running server. A restart stays under about 15 s, inside the client's retry window. A reinstall runs while the server is up (it keeps the code it loaded), and the restart follows it: a reinstall with the server down took 50 s on 2026-10-09, twice the window.
3. **Claude Code gets the token as a fixed header** (`"headers": {"X-A2kay-Token": "<token>"}`), not `headersHelper`. The token is stable across restarts; a helper is one more program that can fail at the moment a reconnect needs it.
4. **Claude Code connects over HTTP directly**, not through the bridge. A remote server must work without a2kay installed on the client.

## Rejected

- **Moving Claude Code to the bridge.** It survives restarts, but every client machine would need a2kay installed, which a remote server must not require.
- **A server that keeps no sessions** (`stateless_http`). It would make a restart invisible and matches the draft spec, but the audit attributes each write to its MCP session, and that attribution would go. Untested with Claude Code. Revisit when the spec revision ships.
- **Holding the port open across a restart** (socket activation, a supervisor that keeps the listener). It removes the refused connection, at the cost of another always-up process; not needed while restarts are rare.

## Consequences

- After an upgrade, a session that was idle through the restart reconnects on its next call. One whose retries ran out shows a2kay as failed and needs `/mcp`.
- `docs/shared-server.md` keeps recommending the HTTP entry with the token inlined.
- Done 2026-10-09 (a2kay-hm69, cli-through-the-server): with a server running, every CLI verb, writes included, runs on the server's CLI endpoint, so writing never needs a restart.
