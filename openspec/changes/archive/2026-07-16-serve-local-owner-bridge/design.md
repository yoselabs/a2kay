# Design — a2kay as an always-on server (local or remote)

> **Converged 2026-07-16** (Alex + Claude), **superseding** the connect-or-start /
> leader-election topology this doc originally proposed. The election machinery is
> **deleted**: a2kay is *always a server you run*, and every client attaches to it
> directly. The reasoning that still stands — the DuckDB single-writer analysis and the
> rejected alternatives — is preserved below. Originally parked behind the a2kit sunset;
> **unparked because sunset Phase 5 shipped the exact substrate this needs** (a FastMCP
> MCP surface + `uds_transport` serve/connect + a token-auth middleware).

## The problem, precisely

- Today each Claude Code session spawns its own `a2kay serve --transport stdio` **child**.
- All sessions on one vault open the same five DuckDB sidecars (graph, activity, audit,
  search, runs). Each store holds **one read-write connection for the process lifetime**.
- DuckDB takes a **process-exclusive OS lock**: one read-write process XOR many read-only,
  never two writers, never mixed. `@audited` writes on **every** verb, so there are no
  pure-read sessions — read-only connections cannot rescue this.
- ⇒ the second session's process dies acquiring the lock. Before `serve-owner-conflict-error`
  this was an opaque `-32000`; now it is a clear "already owned" refusal — but still a refusal.
- It is **lockout, not corruption** — the lock is doing its job. Corruption only appears if a
  botched scheme lets **two writers** coexist (split-brain). The whole burden is: never allow that.

## The resolution: a2kay is always a server

One server process per instance owns the five DuckDB sidecars + the watcher + the job
scheduler. It is **not** spawned per Claude Code session — **you run it** (headless in a
terminal, wrapped in a desktop tray, or as a service on a remote host). Every client —
Claude Code, Claude.ai, ChatGPT, Gemini, a browser — **attaches to it directly**.

DuckDB's single-writer lock stops being something to engineer around and becomes **trivially
satisfied by construction: one server = one writer.**

This **deletes** the machinery the parked design was built around:

```
  ✗ connect-or-start auto-election      ✗ flock gate + stale-socket reclaim races
  ✗ session-as-leader migration          ✗ silent auto-spawn orphan
  ✗ "who becomes owner when A dies"      ✗ the ~150-line singleton-election core
```

The unease that drove all of that — an invisible, parentless daemon nobody explicitly
started that outlives every session — is gone, because **nobody auto-spawns anything.** The
server is a thing you start on purpose and can see and stop.

### Why "dies with the editor" (the LSP model) is impossible here

An LSP dies with its editor because it has **one** parent. a2kay has **N** parents (every CC
session) that must **share one owner** (the DB lock forbids two). "Shared by many sessions"
and "dies with the session that spawned it" are contradictory requirements. The sharing
requirement — which comes from the DB lock, not from taste — **forces** the owner to outlive
any single session. Given that is forced, the design goal is to make the long-lived owner
**legible and controllable** (a server you run), never a spooky orphan.

## Two faces on one server

The server is already an HTTP server, so it exposes two surfaces on one endpoint:

```
  /mcp → agents   (MCP over HTTP; + bearer token when remote)
  /ui  → humans   (browser: catalog of entities + management)          [follow-on]
```

Both work identically whether the server is local or remote. Humans get a web catalog;
agents get MCP; both are just clients of the one server.

## Deployment modes (mutually exclusive per instance)

```
  LOCAL   server on your machine. a tray app owns its lifecycle (status / stop / restart +
          browser shortcuts). local clients attach over a 0700 UDS. auth = unix perms → NO token.
  REMOTE  server on a host (e.g. shen). no local server, no tray (v1). clients attach the
          URL + bearer token directly. the vault lives where the server lives.
```

**Mode switch = presence of a configured remote URL** (absent ⇒ local).

**No daemon ever proxies to another daemon.** A local tray pointed at a remote server
connects **directly** to it (a future "admin mode"); there is no local relay, no
daemon-to-daemon auth. That imagined local↔remote bridge was the source of most of the
apparent complexity — it simply does not exist in this model.

## v1 scope vs follow-ons

```
  v1 (unblocks parallel sessions NOW):
     headless LOCAL server + direct MCP attach. no tray · no token · no remote · no /ui.
     real new work over Phase 5: expose the FULL serve MCP surface for external clients
     (not just the internal job spoke) · settle the local client-attach wiring ·
     per-request audit principal · version handshake.

  Follow-ons (additive, no rework, separate changes):
     TCP + bearer-token bind (remote) · /ui web catalog · the tray app ·
     remote-admin tray · optional connect-or-start auto-spawn convenience.
```

## Transport decision (2026-07-16, spike-backed): one transport, no UDS

**Settled:** a **single** transport for every audience — **bind TCP** (`127.0.0.1` local,
bind + TLS/tailnet remote) + a **token** + FastMCP **`host_origin_protection`**. **UDS is
scrapped from the codebase.** (Spike `scratchpad/owner_server_spike.py`: two concurrent
loopback-TCP clients share one server + one store with no lock conflict — Claim 2 PASS.)

Why UDS lost, having briefly been the local default:

- **Remote forces TCP anyway** (UDS can't cross a network). If TCP+token is mandatory for
  remote and *also* serves local (proven), UDS is a second transport that only covers a case
  TCP already covers — a one-way-to-do-things violation.
- **A token exists regardless** — the job spoke already carries a lease token; remote needs a
  bearer token. UDS's "no token" edge is already spent.
- **The security delta is marginal and closeable.** UDS `0700` is a kernel uid-gate (secure by
  default); loopback TCP reaches parity with a mandatory token on every route +
  `host_origin_protection` (Host-header allowlist, which we *disabled* for the synthetic-host
  UDS and *enable* here) to kill DNS-rebinding. Against the real threats they are equivalent:
  same-uid processes can reach both (they can read the `0600` token file just as they can dial
  the `0700` socket); a browser tab can reach neither.
- **Scrapping UDS deletes complexity:** the 104-byte `sun_path` workaround, `spoke_socket_path`
  short-dir juggling, the `short_sock_dir` fixtures, the `0700`/`0600` umask dance — gone. And
  loopback TCP is **portable to Windows**, where UDS is flaky.

**Consequence — the job spoke folds into the one server.** Today the spoke is a *separate*
FastMCP server on its own UDS. With one always-on server on a loopback port, a job subprocess
just connects to **that** server's wider **api surface** with its lease token. So there is one
server process, three audiences (agent surface for CC/hosted clients, api surface lease-gated
for jobs, `/ui` for browsers later) — not a serve process plus a spoke process.

**CC attach:** Claude Code points at the `http://127.0.0.1:<port>/mcp` URL directly (its
`.mcp.json` supports an `http` server + `headers` for the token). No per-session stdio shim,
no `as_proxy`. If no server is running, a session fails with a clear "start a2kay" message.

**Cost, named plainly:** this migrates the shipped, green Phase-5 spoke off UDS. Cheap —
Phase 5's *substance* (token middleware, client adapter, `type_`/`id_` alias map, result
decode, version handshake) is transport-agnostic and carries; only ~40 lines of UDS
bind/connect become ~20 lines of TCP. It also **cancels** the Phase-7 chore of extracting
`uds_transport` to the shelf (nothing to extract — the module is deleted).

## Alternatives considered and rejected (still valid)

- **Per-session derived DBs / SQLite migration / CRDT merge** — dissolve the DB lock but the
  **watcher and job scheduler each independently want a single owner** (two schedulers = two
  whisper/docling runs). Single-owner is forced regardless of storage engine.
- **Connect-or-start auto-spawn (this doc's original topology)** — REJECTED as the *default*:
  an auto-spawned, parentless, invisible owner is the spooky-orphan the "always a server"
  model exists to avoid, and it drags in mandatory idle-shutdown + a flock stale-reclaim gate.
  Retained only as an **optional convenience** follow-on, never the backbone.
- **Hand-rolled symmetric leader election / peer promotion** — collapses into "an
  auto-supervised server" and forces an init system (failover, thundering herd, wedged-leader
  detection). Deleted in favor of "you run the server."
- **`multiprocessing` primitives (`Connection`, `BaseManager`)** — `recv()` unpickles =
  arbitrary-code-execution for any local peer that completes the handshake; built for trusted
  parent→child trees, not strangers arriving later; sync-only; invents an RPC layer we don't
  need (we already speak MCP). REJECTED.
- **`python-daemon` / PEP-3143 fork-without-exec** — aborts on modern macOS when an ObjC
  `+initialize` was mid-flight. Any detach (if auto-spawn is ever added) uses
  `Popen(start_new_session=True)`, never fork-no-exec.
- **`rpyc`** — object-proxying + CVE-2024-27758 RCE; a second protocol we don't need.
- **launchd socket-activation** — the right mechanism for an installed appliance, wrong for a
  repo under active development (hidden logs, debugger friction, idle-teardown can kill a
  mid-flight job, maximizes version-skew). Kept as the eventual **productionization target**;
  keep socket/token conventions launchd-adoptable.

## Correctness notes that survive

1. **Idle-shutdown is now OPTIONAL, not mandatory.** There is no auto-spawned orphan to reap
   — you start and stop the server yourself. (If the auto-spawn convenience is ever added
   back, idle-shutdown + a liveness probe return as a **mandatory bundle** with it, because
   that path re-creates the parentless daemon.)
2. **No `sun_path` limit** — TCP uses a port, so the macOS 104-byte AF_UNIX path cap (and the
   short-dir juggling it forced) is **gone** with UDS. The rendezvous a server advertises (its
   port + token) is keyed by **(config-home, instance)** — the same identity that scopes the
   DuckDB lock (spike finding: derived state lives at `$CONFIG_HOME/a2kay/<instance>/`, not
   under the vault), so two vaults / instances never collide.
3. **Security.** Bind `127.0.0.1`, require the token on **every** route, and keep
   `host_origin_protection` **on** (Host-header allowlist) so a DNS-rebinding tab cannot drive
   verbs. Same-uid local processes can reach the port and read the `0600` token file — that is
   the accepted boundary (identical to UDS, which same-uid processes can also dial). Real
   remote ⇒ TLS / tailnet + token.
4. **Per-request audit principal.** With N clients on one server, the audit principal SHALL be
   resolved **per request** from the calling MCP session id — not baked once per process at
   `_AuditEmitter` construction. This is the one non-trivial a2kay-side refactor in v1.
5. **Version-skew.** The server advertises its git sha (`serverInfo.version`). A client on a
   **newer** sha SHALL refuse to attach and tell the human to restart the server — loud
   refusal, never auto-restarting a server other sessions are attached to.

## Build-vs-adopt (trimmed to the always-a-server model)

| piece | verdict |
| --- | --- |
| MCP-over-HTTP surface | HAVE — FastMCP `http_app` (Phase 5's server generalizes to agent + api surfaces) |
| TCP serve + connect | ADOPT — `uvicorn` bind `127.0.0.1:<port>` + FastMCP `Client(StreamableHttpTransport(url))` (stdlib/uvicorn, no custom transport) |
| token auth | ADAPT — generalize `spoke_auth.LeaseTokenMiddleware` (lease token → bearer + lease) |
| DNS-rebinding defense | FREE — FastMCP `host_origin_protection` **on** (Host-header allowlist) |
| session identity | FREE — `Mcp-Session-Id` off the stateful HTTP session |
| version handshake | FREE — `serverInfo.version` off the standard `initialize` lifecycle |
| ~~UDS transport · sun_path juggling · separate spoke server~~ | **DELETED** — one TCP transport, spoke folds into the one server |
| ~~flock gate · Popen-detach · election core · as_proxy shim~~ | **DROPPED** — no auto-spawn, no stdio shim in v1 |

## Shelf verdict

With UDS deleted there is **nothing new to shelf**: serving a FastMCP app over TCP + a token
middleware is stock uvicorn + FastMCP + a thin ASGI gate — no substrate-indifferent primitive
worth extracting, and no `uds_transport` to promote (the Phase-7 extraction chore is
cancelled). The election primitive was already deleted. Hold DEEP·STABLE·WINS; revisit only if
a real second consumer (the tray app, a remote deployment) surfaces a genuinely reusable seam.

## Token, when remote arrives (deferred sketch)

A **static bearer token** pasted into client config (exactly the a2web / HA-over-tailnet
pattern already in use) is the pragmatic first cut; OAuth / Google sign-in is a later
nicety, not a dependency. Not in v1.

## Open questions for the follow-on changes

- Exact `/ui` scope (read-only catalog first vs. management actions).
- Tray toolkit + packaging story (native menu-bar vs. a small cross-platform shell), and how
  much of the owner it embeds vs. supervises.
- Remote: where the vault lives (server-side) and how local edits reach it (existing sync).
- Whether the optional connect-or-start convenience is ever worth its mandatory
  idle-shutdown + flock bundle, or whether "just run the server" stays the whole story.
