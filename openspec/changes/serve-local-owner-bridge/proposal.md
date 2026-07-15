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

**Sequencing (revised 2026-07-16):** originally parked as "Phase 8, after the a2kit
sunset." **Unparked** because the sunset's **Phase 5** already shipped the exact substrate
this needs — `uds_transport` (serve/connect over UDS) + a FastMCP `http_app` MCP surface +
`spoke_auth` token middleware. The remaining sunset work (Phase 6 CLI, Phase 7 delete-spine)
is orthogonal. The conflict-error stopgap keeps the current single-session state legible
until this lands.

**Model (converged 2026-07-16 — see `design.md`):** a2kay is **always a server you run**;
clients attach directly. The connect-or-start / leader-election topology this change
originally proposed is **deleted** (an auto-spawned, invisible, parentless daemon is exactly
the spooky orphan we want to avoid). DuckDB single-writer is then satisfied **by
construction**: one server = one writer.

## What Changes

- **v1 — one always-on local server, direct attach.** `a2kay serve` runs a long-lived server
  owning the 5 DuckDB sidecars + watcher + scheduler and exposing the **full** external MCP
  surface. Every Claude Code session attaches directly (local: a `0700` UDS — unix perms are
  the auth, **no token**) and opens no DuckDB of its own, so parallel sessions "just work."
- **No auto-spawn, no election, no daemon chaining.** The user starts the server explicitly;
  if none runs, a session fails with a clear "start a2kay" instruction rather than silently
  becoming an owner. No client ever relays through a second local daemon to reach another.
- **Version handshake:** the server advertises its git sha (`serverInfo.version`); a newer
  client refuses to attach and asks the human to restart — loud refusal, never auto-killing a
  server other sessions use.
- **Per-request audit principal.** Today baked per-process at `_AuditEmitter` construction;
  one-server-many-clients makes that wrong. The principal becomes per-request, threaded from
  the MCP session id. (The one non-trivial a2kay-side refactor.)
- **Adopt/reuse, don't build:** FastMCP `http_app` (MCP surface) + `as_proxy` (stdio↔server
  proxy, if that wiring is chosen), the Phase-5 `uds_transport`, and `spoke_auth` generalized
  to a bearer token when remote arrives. **Dropped:** `filelock`, `Popen`-detach, and the
  ~150-line election core — no auto-spawn means none of it is needed.
- **Follow-on tracks (separate changes, recorded in `tasks.md`):** remote mode (TCP + bearer
  token, hosted clients attach directly) · a `/ui` web catalog of entities · a desktop
  tray/menu-bar app (local lifecycle control + browser shortcuts, later remote-admin) · an
  optional connect-or-start auto-spawn convenience (which re-adds mandatory idle-shutdown).

## Capabilities

### Modified Capabilities
- `serve-single-owner`: the invariant gains a **usable** implementation — many sessions
  share **one always-on server** they attach directly, superseding the bare refusal from
  `serve-owner-conflict-error`.

## Impact

- **Precondition MET (was "blocked on"):** sunset **Phase 5** re-homed the UDS listener +
  MCP-over-UDS client as `uds_transport` (serve/connect) plus a FastMCP `http_app` surface and
  a `spoke_auth` token middleware — the exact substrate this composes on. No backfill needed;
  remaining sunset work (Phase 6 CLI, Phase 7 delete-spine) is orthogonal.
- **Load-bearing adopt: proven.** FastMCP-over-UDS round-trips end to end in Phase 5's shipped
  `uds_transport` + `UdsSpokeClient` (job spoke). Impl notes carried forward:
  `http_app(host_origin_protection=False)` is required for a synthetic-host UDS, and the
  client factory must accept `**kwargs`.
- a2kay-side refactor: per-request audit principal (touches the audit emitter/middleware).
- Realizes philosophy §6 (one owning process per instance; every client attaches) for the
  local case, without the election machinery §6 might have implied.
