> **Converged 2026-07-16 → unparked.** a2kay is *always a server you run*; clients attach
> directly. The connect-or-start / election topology is **deleted** (see `design.md`). The
> precondition (a re-homed UDS serve substrate) was met by sunset **Phase 5**
> (`uds_transport` + FastMCP `http_app` + `spoke_auth` token middleware). Test-first per
> AGENTS.md §2; each task a green `make check` step.

## 0. Precondition — MET

- [x] 0.1 Sunset Phase 5 re-homed the UDS listener + MCP-over-UDS client (`uds_transport`
  serve/connect) and a token-auth middleware (`spoke_auth`) in a composable, FastMCP-native
  form. No backfill needed.

## 1. Wiring settled (spike done) — one transport, no UDS

- [x] 1.1 Spike `scratchpad/owner_server_spike.py` — two concurrent **loopback-TCP** clients
  share ONE server + ONE store, no lock conflict (Claim 2 PASS). Decision (see `design.md`):
  a **single** transport — bind TCP (`127.0.0.1` local / +TLS remote) + token +
  `host_origin_protection` — for agents, jobs, and remote. **UDS is scrapped.** Bonus finding:
  DuckDB's lock is inter-process (same process may reopen), so one shared server is the fix;
  and the lock/rendezvous identity is (config-home, instance), not vault path.

## 2. Migrate the job spoke off UDS → the one TCP server (delete uds_transport) ✓

- [x] 2.1 A leased job subprocess reaches the **api surface** over loopback TCP (lease token)
  and its writes funnel into the one single-writer core. Shipped `net_transport`
  (`serve_over_tcp`/`connect`), renamed `UdsSpokeClient`→`SpokeClient` (connects over the URL),
  `spoke_uds`→`spoke_url` end to end (spawner/scheduler/jobsdk env `A2KAY_SPOKE_URL`). Re-homed
  `test_spoke` + all spoke e2es onto `serve_spoke` (loopback TCP). Phase 5's substance (token
  middleware, alias map, decode, version handshake) carried unchanged.
- [x] 2.2 Deleted `src/a2kay/uds_transport.py` + `test_uds_transport.py`, `spoke_socket_path`
  and its `sun_path` machinery, and the `short_sock_dir` fixture. Cancelled the sunset
  **Phase 7** chore of extracting `uds_transport` → `packages/uds-transport`. `make check`
  green (974 passed, 2 skipped).

## 3. The always-on server (one process, agent + api surfaces) ✓

- [x] 3.1 `tests/test_serve_shared_e2e.py`: the real shipped `build_serve_server` (agent
  surface) over an ephemeral loopback port; **two concurrent** FastMCP clients each create a
  distinct entity and read the OTHER's — one shared single-writer store, **no second DuckDB
  open**, no lock conflict. Validates `host_origin_protection` **on** for the agent surface
  (DNS-rebinding defense). The api-surface spoke co-resides on its own loopback port.
- [x] 3.2 Startup/teardown ordering (open DuckDB RW → bind → serve; teardown reverse,
  Invariant D) is the existing serve-lifespan behavior (preserved from Phase 4/5) and is
  exercised by the new e2e's lifespan teardown + `test_serve` / `test_owner_conflict_boot`.

## 4. Per-request audit principal (a2kay refactor) ✓

- [x] 4.1 `tests/test_audit_principal_e2e.py`: two concurrent clients on ONE serve process each
  `entity.create`; their audited rows carry **two distinct, non-null** principals (not one
  process-wide value, not `None`) — read off the shared `c.audit` store before Invariant-D
  teardown closes it.
- [x] 4.2 `_AuditEmitter.emit` now resolves the principal **per invocation** from the live
  FastMCP request context (`_current_context` → `session_id`) via `_request_principal()`,
  falling back to the constructed principal off an MCP request (CLI/tests). No longer baked at
  construction. Off-context callers are unchanged (resolve to `None` → fall back).

## 4b. Serve/spoke concurrency hardening (bugs found running §3/§4 under load) ✓

A flaky deadlock (~8–36% under concurrent job dispatch, never in isolation) wedged the suite.
Root-caused, not masked:

- [x] 4b.1 **sse-starlette shutdown-flag poison.** `AppStatus.should_exit` is a process-global
  set once and never reset; our `serve_over_tcp` teardown sets uvicorn's `should_exit`, whose
  watcher copies it into that global, then every later SSE `initialize` response in the process
  aborts ("ASGI callable returned without completing response") and the mcp client silently
  hangs. Fix: the internal spoke serves `json_response=True` (short-lived sync RPC has no
  business on SSE), and `serve_over_tcp` resets the global on startup so the SSE agent surface
  is protected too. Proven: 25/25 concurrent-combo runs clean (was 16–23/25).
- [x] 4b.2 **`serve_over_tcp` teardown hang.** `should_exit=True` alone waits for open
  connections to drain forever; added `force_exit=True` + `asyncio.wait_for(task, 5)`.
- [x] 4b.3 **Unbounded spoke connect.** `SpokeClient._ensure` now bounds `__aenter__`
  (10s) and retries on a fresh loop (×3) — a job can never hang indefinitely on connect.
- [ ] 4b.4 *(follow-up, non-blocking)* file upstream issues: sse-starlette never-reset global;
  mcp python-sdk client swallowing a stream-end-without-response instead of erroring.

## 5. Version handshake ✓

- [x] 5.1 `tests/test_serve_version_skew.py`: the real serve server advertises an **orderable**
  build identity (`{version}+{count}.g{sha}`, git commit count = monotonic clock) on
  `serverInfo.version` over the wire; a client reads it and `check_attach_version` **refuses**
  a strictly-newer client with a *restart the server* instruction (never auto-restart), while
  equal / older / undecidable (git-less wheel, missing suffix) identities attach — nobody is
  locked out. New `src/a2kay/serve_version.py` (`build_identity` + `check_attach_version` +
  `ServerVersionSkewError`); `_a2kay_version()` now advertises `build_identity()` (the spoke's
  major-version check reads only the leading `{version}`, unaffected). The agent-surface
  client in v1 is Claude Code attaching directly (no a2kay stdio shim), so the enforced caller
  is a2kay's own clients/healthcheck; §6 wires the recipe's legible-error path to it.

## 6. Client wiring + make it real ✓

- [x] 6.1 Shipped the recipe in `docs/shared-server.md`: `a2kay serve --transport http --port
  8000` (the shared server), `export A2KAY_TOKEN=$(a2kay token)`, and the `.mcp.json` `http`
  entry with `headers: {"X-A2kay-Token": "${A2KAY_TOKEN}"}` (static — survives a restart).
  New agent-surface auth: `server_token.py` (`resolve_server_token` mints a stable 0600
  per-instance token; `ServerTokenMiddleware` constant-time-gates every HTTP request, 401 on
  miss/mismatch; `host_origin_protection` stays on for rebinding defense). `serve()`'s http
  path now runs `build_agent_http_app(server, token)` under uvicorn (shared with the e2e).
  Legible "start a2kay first": `a2kay status` probes the surface and either confirms the
  server+version or prints the exact start command (CC only ever shows `-32000`); a newer
  local checkout is reported as a restart-needed skew (§5). Q2 deferred by Alex → native-app
  packaging is the T3 follow-on; v1 keeps `serve` stdio-default + documents the http flag.
- [x] 6.2 `tests/test_owner_bridge_e2e.py`: the **exact** production surface
  (`build_agent_http_app`) — a no-token client is refused (401), two token-bearing sessions
  share one server + one store (each reads the other's write, no second DuckDB open, no lock
  conflict), and their audited writes carry two distinct, non-null principals. Plus
  `tests/test_server_token.py` (mint-once/0600/gate) and `tests/test_owner_bridge_cli.py`
  (`token` stable, `status` down → start instruction + exit 1).

---

## Follow-on tracks (NOT v1 — separate changes; recorded to keep the picture)

- [ ] **T1 · Remote mode.** TCP + bearer-token bind (generalize `spoke_auth` lease → bearer),
  bind `127.0.0.1` / TLS / tailnet, config URL = mode switch, vault-lives-on-server. Enables
  hosted clients (Claude.ai / ChatGPT / Gemini) to attach directly.
- [ ] **T2 · `/ui` web catalog** *(its own track — Alex, 2026-07-16)*. A browser face served
  by the same server: catalog of entities + management. Read-only catalog first, actions
  later. Tray "open catalog" shortcut just opens `<server>/ui`.
- [ ] **T3 · Tray / menu-bar app.** Desktop lifecycle control of the local server
  (status / RAM / stop / restart) + browser shortcuts. Later: remote-admin mode (points at a
  remote server directly; token/creds for admin actions).
- [ ] **T4 · Optional connect-or-start convenience.** Auto-spawn the server on first client if
  absent — only if "just run the server" proves too manual. Reintroduces mandatory
  idle-shutdown + a flock stale-reclaim gate as a bundle (see `design.md` correctness §1).
