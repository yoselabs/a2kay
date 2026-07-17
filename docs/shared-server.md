# Running one a2kay server for many sessions

a2kay owns its derived state (five DuckDB sidecars) with a **single-writer** lock. If every
Claude Code session launches its own a2kay subprocess, the second one to open the DuckDBs is
refused and the session shows `Failed to reconnect to a2kay: -32000`.

The fix is the model a2kay commits to in [`design/philosophy.md`](design/philosophy.md) §6:
**one owning process per instance; every client attaches.** You run one long-lived server;
all your Claude Code sessions attach to it over loopback HTTP. One writer, no collision,
parallel sessions "just work."

## The fastest path: run it as the menu-bar app

The manual steps below are the mechanism; the **menu-bar app** is the ergonomic front for
them. Build the dev bundle and launch it — starting the app *is* starting the owning server:

```bash
make app          # builds dist/a2kay.app (+ dist/a2kay.dmg)
open dist/a2kay.app
```

An `a2kay` icon appears in the menu bar. It owns the daemon for its lifetime; its menu gives
you **Copy .mcp.json snippet** (the canonical recipe — see §3), **Copy token**, **Restart**
(offered on version skew), **Open logs**, and **Quit** (a graceful, ordered shutdown). The
icon reflects health at a glance (`●` up · `⚠` down · `⇡` skew). This is a dev artifact:
ad-hoc signed (right-click → Open the first time), and it shells out to *this* checkout via
`uv` — so a recipient needs the checkout + uv. See
[`packaging/macos/build_app.sh`](../packaging/macos/build_app.sh).

The rest of this doc is the equivalent by hand — useful for a headless box, CI, or when you
want the server without the GUI.

## 1. Start the server (once)

In a terminal you keep open (or the menu-bar app above, or a background service):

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

Don't hand-write this block — generate the canonical recipe and paste it into your project's
`.mcp.json` (or `~/.claude.json`), replacing the stdio a2kay entry:

```bash
a2kay snippet --port 8000        # or the app's "Copy .mcp.json snippet"
```

It emits the exact `http` entry with the token **already resolved and inlined**, so it
attaches with no further edits:

```json
{
  "mcpServers": {
    "a2kay": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp/",
      "headers": { "X-A2kay-Token": "<your instance token>" }
    }
  }
}
```

Prefer to keep the secret out of `.mcp.json`? Use the env-indirection form instead —
`"X-A2kay-Token": "${A2KAY_TOKEN}"` with `export A2KAY_TOKEN=$(a2kay token)` from §2 in your
shell profile. Both survive a server restart unchanged (the token is stable). A non-default
instance keys under `a2kay-<instance>` so several daemons can coexist in one file.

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
  boundary the old UDS had. Real remote exposure (TLS / tailnet, hosted clients) is the T1
  remote-mode follow-on (see `serve-owner-bridge` deferred tasks).
- **You start it explicitly.** No auto-spawn, no invisible daemon — an unsupervised orphan is
  exactly what this model avoids. Launching (or quitting) the menu-bar app is the explicit
  start/stop; OS auto-start (launchd / login item) is the deferred T4 follow-on.
- **Version skew is git-sha level.** Uncommitted working-tree edits to a running server are not
  detected; restart the server after changing its code.
