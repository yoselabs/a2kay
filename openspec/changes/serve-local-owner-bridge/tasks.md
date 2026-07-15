> **Parked.** Blocked on the a2kit → FastMCP-helpers sunset
> (`refound-a2kit-as-fastmcp-helpers`). Do not start until that migration has re-homed the
> UDS serve substrate composably. Task 1 is a falsification spike, not wiring.

## 0. Precondition (cross-program)

- [ ] 0.1 Confirm the a2kit sunset re-homed the UDS listener + httpx-over-UDS client (today
  a2kit `SpokeClient`) in a composable form a2kay can consume over plain FastMCP. If not,
  this change backfills it before proceeding.

## 1. Spike the one load-bearing adopt (falsify first)

- [ ] 1.1 Throwaway script: a FastMCP **client** over an httpx UDS transport talking to a
  FastMCP **owner** served via uvicorn `uds=`, round-tripping a tool call. Confirm
  `as_proxy` forwards a client feature (e.g. progress) end-to-end. If this seam does not
  hold, the whole design is wrong — stop and rethink before any wiring.

## 2. Singleton-election core (pure + detach)

- [ ] 2.1 Test first: a **pure** election function `(probe_result, lock_result) → OWNER |
  PROXY` covering every combination (socket absent, socket stale, socket live, lock free,
  lock held, race-lost). No IO in the pure core.
- [ ] 2.2 Implement the election core: probe socket → `flock` gate → decide OWNER/PROXY.
  Stale-socket unlink happens **only while holding the flock**.
- [ ] 2.3 Integration test the real detach: `Popen(start_new_session=True)` owner over a
  tmpdir UDS; assert a second invocation **proxies** (does not spawn a second owner) and
  that killing the owner lets the next invocation re-acquire cleanly.

## 3. Owner lifecycle (in scope from the start)

- [ ] 3.1 Test first: startup ordering **flock → open 5 DuckDB RW → bind socket → pidfile**,
  teardown in reverse; a partial DuckDB-open failure aborts and releases the flock (no
  half-owner advertised on the socket).
- [ ] 3.2 Test first: **idle-shutdown** — the owner exits N seconds after the last client
  detaches; a liveness probe marks a wedged owner detectably-dead. Implement both.
- [ ] 3.3 Socket path in `~/Library/Application Support/a2kay/<vault-hash>/` (0700), short
  enough for the 104-byte macOS `sun_path` limit; assert a deep vault path still fits.

## 4. Proxy + mode selection

- [ ] 4.1 Local-mode follower = FastMCP `as_proxy` over the UDS client. Test frame + client-
  feature forwarding through the proxy.
- [ ] 4.2 Mode switch by **presence of a configured remote URL**: no URL ⇒ connect-or-start
  local; URL set ⇒ attach the URL, never start a local owner. Test both.

## 5. Version handshake

- [ ] 5.1 Test first: a client on a newer git sha than the owner (`serverInfo.version`)
  **refuses to proxy** and tells the human to restart — default policy is loud refusal, not
  auto-killing a daemon with attached siblings.

## 6. Per-request audit principal (a2kay refactor)

- [ ] 6.1 Test first: with N clients on one owner, each audited row carries the **calling
  session's** principal, not a process-wide one.
- [ ] 6.2 Thread principal per-request from the MCP session id into `_AuditEmitter`;
  it is no longer baked at construction.

## 7. Shelf extraction (last, only once proven)

- [ ] 7.1 After real two-window use has exercised the core, extract the substrate-indifferent
  "connect-or-start local singleton daemon" (zero MCP knowledge, fastmcp-free) to the shelf.
  a2kay keeps the DuckDB/idle/version policy; the proxy stays FastMCP. Do NOT extract before
  a real consumer shape is proven.
