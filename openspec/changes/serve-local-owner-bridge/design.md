# Design — local-owner bridge

Captured from an explore session (2026-07-14/15), incl. two Fable-council consults and
source-verification against FastMCP v2.14.7 and a2kit ADR 0032. Parked until the a2kit
sunset completes; recorded here so the reasoning survives the migration.

## The problem, precisely

- Each Claude Code session spawns its own `a2kay serve --transport stdio`.
- All sessions on one vault open the same five DuckDB sidecars (graph, activity, audit,
  search, runs). Each store holds **one read-write connection for the process lifetime**.
- DuckDB takes a **process-exclusive OS lock**: one read-write process XOR many read-only,
  never two writers, never mixed. `@audited` writes on **every** verb, so there are no
  pure-read sessions — read-only connections cannot rescue this.
- ⇒ second session's process dies acquiring the lock. Today: opaque `-32000`.
- It is **lockout, not corruption** — the lock is doing its job. Corruption only appears if
  a botched scheme lets **two writers** coexist (split-brain). The whole correctness burden
  below is about never allowing that.

## Why not the alternatives (rejected, on purpose)

- **Per-session derived DBs / SQLite migration / CRDT merge** — dissolve the DB lock but the
  **watcher and job scheduler each independently want a single owner** (two schedulers = two
  whisper/docling runs). The DB lock is the *first* symptom of "one process per instance,"
  not the cause. So single-owner is forced regardless of storage engine.
- **Hand-rolled symmetric leader election / spawn-or-connect peer promotion** — collapses
  into "an auto-supervised server" and forces us to write an init system (failover,
  thundering herd, stale socket, wedged-leader detection). Rejected in favor of the simpler
  **connect-or-start with stateless proxies** (no in-place promotion).
- **`multiprocessing` primitives (`Connection`, `BaseManager`)** — REJECTED decisively:
  `recv()` unpickles = arbitrary-code-execution for any local peer that completes the
  handshake (CPython docs say so); built for *trusted parent→child* trees, not strangers
  arriving later; sync-only; and invents an RPC layer we don't need (we already speak MCP).
- **`python-daemon`/PEP-3143 fork-without-exec** — crashes on modern macOS when any ObjC
  `+initialize` was mid-flight (`fork() was called` abort). Use `Popen(start_new_session=
  True)` for a fresh detached interpreter instead.
- **`rpyc`** — object-proxying + CVE-2024-27758 RCE; second protocol we don't need.
- **launchd socket-activation** — the *right* mechanism for an installed appliance, wrong
  for a repo under active development (hidden logs, debugger friction, idle-teardown can kill
  a mid-flight job, maximizes version-skew). Kept as the **productionization target** the
  local shim bridges toward; design the socket/token conventions to be launchd-adoptable.

## Topology: connect-or-start + stateless proxies

Every stdio invocation is a thin proxy; the *first* one also starts the shared owner as a
side effect. No peer voting, no followers-promoted-in-place.

```
  serve (local mode) → connect to instance socket?
      ├─ yes → owner live → become FastMCP proxy to it
      └─ no  → atomically become owner (ordering below) → connect + proxy
                  └─ lost the race → connect + proxy
```

If the owner dies, every proxy just re-runs connect-or-start — idempotent, serialized by the
atomic gate. Stateless proxies = most failover complexity evaporates.

## The three-tier decomposition (where each piece lives)

```
  shelf (substrate-indifferent) ── connect-or-start-local-singleton:
      probe socket → flock gate → run on_acquire | proxy; detach via Popen.
      ~150 lines, ZERO MCP knowledge. Reusable by any tool wanting a shared
      expensive local daemon (model/embedding servers, watchers), not just
      exclusive-writer apps. THIS is the shelf primitive — extracted last, once proven.

  FastMCP (external adopt) ──────── as_proxy / ProxyClient: MCP frame forwarding.
      Forwards all five client features (roots, sampling, elicitation, logging,
      progress) — verified in proxy.py. NOT ours to build.

  a2kay (policy) ────────────────── on_acquire = open the 5 DuckDBs · idle-shutdown
      timeout · version-skew rule · per-request audit principal · socket-path policy.
```

Seam rule: **thin mechanism generic, policy injected.** The election primitive must not know
what a DuckDB is, what "stale" means, or when to idle-out — those are `on_acquire` + policy
callbacks a2kay supplies.

## Build-vs-adopt ledger (source-verified, FastMCP v2.14.7)

| piece | verdict |
| --- | --- |
| MCP proxy (follower forwards frames) | ADOPT — FastMCP `as_proxy` / `ProxyClient` |
| UDS client | ADOPT — `httpx.AsyncClient(transport=AsyncHTTPTransport(uds=...))` via FastMCP `httpx_client_factory`; a2kit `SpokeClient` already does this |
| UDS server | ADOPT — `run_http_async(uvicorn_config={"uds": ...})`; a2kit already binds a 0600 UDS with stale-node unlink |
| flock gate | ADOPT — `filelock` (auto-releases on SIGKILL) or ~5 lines `fcntl.flock` |
| detach | ADOPT — `subprocess.Popen(start_new_session=True)`; never fork-no-exec |
| session identity | FREE — `Mcp-Session-Id` off the stateful HTTP session |
| version handshake | FREE — `serverInfo.version` off the standard `initialize` lifecycle |
| singleton-election core | BUILD — the ~150 lines nobody packages (watchman/adb/gpg-agent/ssh-ControlMaster all hand-roll it) |
| `mcp-proxy` / `supergateway` | REJECT — pure transport bridges; spawn one backend per session = the fan-out we escape |

## Correctness core (this is where it goes wrong)

1. **Idle-shutdown is the sleeper.** The owner outlives every client; if nothing kills it, a
   wedged/stale owner holds all five DuckDB locks forever = the original lockout, now behind
   a parentless daemon. Idle-shutdown + a liveness probe are **in scope from commit one**
   (cf. `mcp-hub --auto-shutdown --shutdown-delay`).
2. **Three arbiters, not one.** There is the flock, the socket bind, AND five DuckDB opens
   that can *partially* fail. Safe order: **flock (gate) → open all 5 DuckDB RW
   (confirm-or-abort) → bind socket (advertise) → write pidfile**; tear down in reverse.
   **Unlink a stale socket only while holding the flock.** The flock is the single gate;
   DuckDB-open is confirmation, never a co-equal arbiter.
   **The socket file *mostly is* the lock — where the flock actually earns its keep.**
   The probe is connect-and-ping: pong ⇒ live owner ⇒ proxy; no pong within a short
   timeout ⇒ stale ⇒ reclaim. For a **fresh start (no socket yet) the bind self-serializes**
   — two racers both `bind()`, the kernel lets exactly one win, the loser gets `EADDRINUSE`,
   sees it lost, and proxies. No separate lock needed for that case; the socket *is* the
   mutex. The `flock` guards exactly **one** narrower race: *stale socket + two simultaneous
   reclaimers* both unlinking-and-rebinding, where one can delete the other's fresh node.
   It's a `flock` (not the socket) for that step because the kernel **auto-releases it on
   crash/SIGKILL**. And even without it the **DuckDB write-lock is the final backstop** — two
   racers cannot both open the DBs read-write, so the loser throws `OwnerConflictError` (the
   `serve-owner-conflict-error` stopgap) and re-elects. So: **v1 may ship socket-bind +
   DuckDB-lock and add the flock only if the stale-reclaim race proves real.** The ping/pong
   *timeout* (~1–2s, not 10) is specifically the **wedged-owner** detector (accepts the
   connection but never answers) — a plain dead socket fails `connect()` instantly. Defense
   in depth: socket = discovery + fresh-start mutex, flock = stale-reclaim guard, DuckDB
   lock = safety net.
3. **Version-skew restart thrash.** A newer client forcing an owner restart drops every
   attached sibling. Under frequent `git pull`, prefer **loud refusal → human restart** over
   automatic regicide.
4. **104-byte macOS `sun_path` limit** (not 108). A socket under a deep repo path silently
   overflows. Put it in `~/Library/Application Support/a2kay/<vault-hash>/` (short, 0700,
   per-user), keyed by a hash of the vault path — **not** under the repo.

Testing: split a **pure election function** `(probe_result, lock_result) → OWNER | PROXY`
(unit-test exhaustively) from the real detach (integration-test with a subprocess + tmpdir
socket + assert second invocation proxies). The split is also what keeps the module deep.

Security: UDS in a 0700 dir is safe (macOS enforces connect-time perms on AF_UNIX). If the
launchd `type: http` TCP route is ever taken, bind 127.0.0.1 + a per-boot bearer token
(CC `headersHelper` hook) — an open loopback port is reachable by any local process / a
DNS-rebinding tab.

## Shelf verdict

DEFER extraction until the election core is **proven by real two-window use**. It is
rule-of-*one* today. The second consumer that earns shelf promotion is a second app that
**holds a process-exclusive local resource AND is launched once-per-client-session** — not
merely "serves MCP." Per a2kit ADR 0032's method: compose FastMCP inline, let real usage fix
the signature, extract the proven helper last.

## User steer (2026-07-16) — read this first when unparking

Alex's direction after re-reading the above. These **revise** the topology and shelf
verdict; reconcile them before writing code.

1. **A plain standalone daemon must be a first-class, explicit option** — not just the
   auto-magic connect-or-start. i.e. `a2kay` runs as a long-lived server you start once, and
   every Claude Code session points its MCP config at that server as an ordinary client. He
   wants to **simplify**: prefer "start the daemon, connect to it" over the connect-or-start
   election dance where ergonomics allow. (Connect-or-start can still exist as a convenience
   layer, but the daemon-you-run is the mental model he's buying.)
2. **He accepts the UX cost knowingly.** Downside: jobs (watcher/scheduler) only run while
   the daemon is up → users may hit "why aren't my jobs running?". He judges that a **fair**
   trade: it's reasonable to require every user to have a session/daemon with the a2kay MCP
   running for jobs to fire. Surfacing this via an instruction is optional ("maybe not even
   build an instruction, I don't know") — don't over-invest in hand-holding.
3. **Build the substrate mostly IN THE SHELF, as a reusable package** — he expects to reuse
   it later (incl. the proxy/"pump" direction). This **pushes against** the "Shelf verdict"
   above ("DEFER, rule-of-one"). Treat the reuse intent as a real second-consumer signal:
   the shelf bar may be met sooner than that section assumes. Still hold the DEEP·STABLE·WINS
   line — but design the election/daemon core shelf-shaped from the start, not as an
   afterthought extraction.
4. **Sequencing agreed:** fixture-vault (markdown copy + reindex) unblocks migration testing
   NOW; bridge stays parked behind sunset Phases 5→7; then build this. He'll remind me of
   these four points when we return to the UDS work.

## Open questions for Program 2

- Multi-instance rendezvous: port/socket-per-instance vs one owner path-multiplexing
  instances. For ~2 personal vaults, socket-per-instance keyed by vault-hash is the boring
  correct answer, and it finally makes `registry.yml` a real rendezvous file.
- Exact idle-shutdown policy (delay; does "busy with a job" veto idle-out?).
- Where the re-homed UDS serve substrate lands post-sunset (inline vs its own tiny helper).
