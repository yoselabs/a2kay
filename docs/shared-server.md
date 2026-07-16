# Running one a2kay server for many sessions

a2kay owns its derived state (five DuckDB sidecars) with a **single-writer** lock. If every
Claude Code session launches its own a2kay subprocess, the second one to open the DuckDBs is
refused and the session shows `Failed to reconnect to a2kay: -32000`.

The fix is the model a2kay commits to in [`design/philosophy.md`](design/philosophy.md) §6:
**one owning process per instance; every client attaches.** You run one long-lived server;
all your Claude Code sessions attach to it over loopback HTTP. One writer, no collision,
parallel sessions "just work."

## 1. Start the server (once)

In a terminal you keep open (or a background service / the tray app once it ships — the
[T3 follow-on](../openspec/changes/serve-local-owner-bridge/tasks.md)):

```bash
a2kay serve --transport http --port 8000
```

This process owns the DuckDB sidecars, the file watcher, and the job scheduler for its
lifetime. `stdio` remains the default transport for the legacy single-session config; the
shared server is the `--transport http` mode.

## 2. Get the token

The agent surface binds `127.0.0.1`, which any same-host process can dial, so it is gated by
a per-instance token. It is minted once to a `0600` file under the instance's derived root
and is stable across restarts:

```bash
export A2KAY_TOKEN=$(a2kay token)
```

Put that `export` in your shell profile so every session inherits it.

## 3. Point Claude Code at it

In your project's `.mcp.json` (or `~/.claude.json`), replace the stdio a2kay entry with an
`http` one. Because the token is stable and read from the environment, this recipe survives a
server restart unchanged:

```json
{
  "mcpServers": {
    "a2kay": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp/",
      "headers": { "X-A2kay-Token": "${A2KAY_TOKEN}" }
    }
  }
}
```

Open as many Claude Code sessions as you like — every one attaches to the single server. Each
session's writes are audited under its own principal (the MCP session id), so provenance stays
per-session even though they share one process.

## 4. When something is wrong

Claude Code renders a down or unreachable server as an opaque `-32000`. To see what is actually
happening, ask a2kay:

```bash
a2kay status --port 8000
```

- **Server up** → prints the URL and the running version.
- **Nothing listening** → prints `no server reachable … — start one with: a2kay serve
  --transport http --port 8000` and exits non-zero. That is your "start a2kay first."
- **Your checkout is newer than the running server** (you `git pull`ed while it was up) → prints
  a version-skew message telling you to **restart the server** to pick up your code. a2kay never
  auto-restarts a server other sessions may be attached to.

## Boundaries (v1)

- **Local only.** The token + loopback bind + host/origin protection is the same same-uid
  boundary the old UDS had. Real remote exposure (TLS / tailnet, hosted clients) is the
  [T1 remote-mode follow-on](../openspec/changes/serve-local-owner-bridge/tasks.md).
- **You start it explicitly.** No auto-spawn, no invisible daemon — an unsupervised orphan is
  exactly what this model avoids. Auto-start is an optional [T4 follow-on].
- **Version skew is git-sha level.** Uncommitted working-tree edits to a running server are not
  detected; restart the server after changing its code.
