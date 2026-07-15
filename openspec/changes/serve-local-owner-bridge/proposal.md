## Why

a2kay can serve only **one** session per vault at a time (see `serve-owner-conflict-error`):
per-session stdio subprocesses each try to open the same DuckDB sidecars, and DuckDB's
process-exclusive write lock lets the second session's process die. For a personal KB tool,
**local multi-session is the default experience, not an edge case** — a user opens a second
window and is blocked. That blocks adoption.

The fix is the deployment model a2kay already committed to in `docs/design/philosophy.md`
§6: **one owning process per instance; every client attaches.** This change brings that
model to the **local** case with zero operator ceremony, so opening a second session "just
works" without the user running or supervising a server.

**Sequencing (decided):** this lands **after** the a2kit → FastMCP-helpers sunset
(a2kit ADR 0032 `refound-a2kit-as-fastmcp-helpers`). Until then, single-session-only stands
and the conflict-error stopgap keeps it legible. This change is captured now so the
crystallized design survives the migration; it is **parked** until Program 2 opens.

## What Changes

- **Local mode (default, zero-config): connect-or-start.** The stdio entrypoint tries to
  connect to the instance's unix socket. If a live owner answers, the process becomes a
  thin **stdio↔socket proxy** forwarding MCP frames. If nobody answers, it atomically
  becomes the **owner** (a detached, parent-outliving daemon) that opens the DuckDB
  sidecars, runs the watcher + job scheduler, and listens on the socket.
- **Server mode (opt-in): attach a URL.** When a remote endpoint URL is configured, clients
  attach it directly (no proxy shim, no local owner). **The presence of a configured URL is
  the mode switch** — no local URL ⇒ local mode.
- **Idle-shutdown + liveness** on the owner, from commit one (an owner that never exits
  re-creates the original lockout behind a daemon with no visible parent).
- **Version handshake:** the owner advertises its git sha (`serverInfo.version`); a client
  on a newer sha SHALL NOT silently proxy into stale code. Default policy: **loud refusal /
  human-driven restart**, not automatic regicide of a daemon siblings are using.
- **Per-request audit principal.** Today the audit principal is baked per-process at
  `_AuditEmitter` construction; one-owner-many-clients makes that wrong. The principal
  becomes per-request, threaded from the MCP session id.
- **Adopt, don't build** (see `design.md`): FastMCP `as_proxy`/`ProxyClient` (the proxy),
  `filelock`/`fcntl.flock` (the gate), `subprocess.Popen(start_new_session=True)` (detach),
  raw asyncio AF_UNIX socket speaking MCP (the transport). The only hand-written piece is a
  ~150-line singleton-election core.
- **Shelf extraction (deferred to end):** once the election core is proven by real
  two-window use, extract the **substrate-indifferent** part — "connect-or-start a local
  singleton daemon", zero MCP knowledge — to the shelf as a reusable primitive. The proxy
  stays FastMCP; the DuckDB/idle/version policy stays in a2kay.

## Capabilities

### Modified Capabilities
- `serve-single-owner`: the invariant gains a **usable** implementation — many sessions
  share one owner via connect-or-start + proxy (local) or URL attach (server), superseding
  the bare refusal from `serve-owner-conflict-error`.

## Impact

- **Blocked on:** the a2kit sunset (`refound-a2kit-as-fastmcp-helpers`). That migration MUST
  re-home the UDS listener + httpx-over-UDS client (today borrowed from a2kit `SpokeClient`)
  in a composable form, or this change backfills it. Flagged as a cross-program dependency.
- **First task is a spike**, not wiring: prove the single load-bearing adopt — a FastMCP
  client over an httpx UDS transport talking to a FastMCP owner over uvicorn `uds=` — before
  committing the design.
- a2kay-side refactor: per-request audit principal (touches `core/audit_middleware.py`).
- Superseded ADR-wise by nothing yet; this realizes philosophy §6 locally.
