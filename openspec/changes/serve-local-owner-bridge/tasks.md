> **Converged 2026-07-16 → unparked.** a2kay is *always a server you run*; clients attach
> directly. The connect-or-start / election topology is **deleted** (see `design.md`). The
> precondition (a re-homed UDS serve substrate) was met by sunset **Phase 5**
> (`uds_transport` + FastMCP `http_app` + `spoke_auth` token middleware). Test-first per
> AGENTS.md §2; each task a green `make check` step.

## 0. Precondition — MET

- [x] 0.1 Sunset Phase 5 re-homed the UDS listener + MCP-over-UDS client (`uds_transport`
  serve/connect) and a token-auth middleware (`spoke_auth`) in a composable, FastMCP-native
  form. No backfill needed.

## 1. Settle + prove the local client-attach wiring (falsify first)

- [ ] 1.1 Spike (throwaway): can **two** Claude Code sessions attach to one always-on local
  a2kay server with **neither** opening a DuckDB of its own? Try both wirings from `design.md`
  — (a) UDS 0700 + a thin `serve --transport stdio` proxy (FastMCP `as_proxy` over the Phase-5
  uds client) and (b) `127.0.0.1:<port>` HTTP url configured directly. Pick one, record why.
  If neither lets two sessions share the one writer cleanly, stop and rethink before wiring.

## 2. The always-on server (the full serve surface, not just the spoke)

- [ ] 2.1 Test first: `a2kay serve` binds the **full** external MCP surface (today Phase 5
  serves the whole `mcp` surface for stdio and the narrower `api` surface only to the internal
  job spoke) over the chosen local transport, owning the 5 DuckDBs + watcher + scheduler. Two
  concurrent external clients share it; **no second DuckDB open**.
- [ ] 2.2 Test first: startup ordering **open 5 DuckDB RW (confirm-or-abort) → bind → serve**,
  teardown in reverse (Invariant D: services stop before DuckDB handles close). A partial
  DuckDB-open failure aborts cleanly with nothing advertised on the socket.
- [ ] 2.3 [only if wiring (a)] Socket path in `~/Library/Application Support/a2kay/<vault-hash>/`
  (0700), within the 104-byte macOS `sun_path` limit; assert a deep vault path still fits.

## 3. Per-request audit principal (a2kay refactor)

- [ ] 3.1 Test first: with N clients on one server, each audited row carries the **calling
  session's** principal, not a process-wide one.
- [ ] 3.2 Thread the principal per-request from the MCP session id into `_AuditEmitter`; it is
  no longer baked at construction.

## 4. Version handshake

- [ ] 4.1 Test first: a client on a **newer** git sha than the server (`serverInfo.version`)
  **refuses to attach** and tells the human to restart the server — loud refusal, not
  auto-restarting a server other sessions are attached to.

## 5. Client wiring + make it real

- [ ] 5.1 Ship the config recipe (`.mcp.json` / MCP client config) that points multiple CC
  sessions at the one server so a second session "just works." A legible error when no server
  is running ("start a2kay first") if wiring (a) is chosen.
- [ ] 5.2 Prove it end-to-end: two real sessions against one server, concurrent audited
  writes, distinct principals, no lock conflict — the scenario from the spec.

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
