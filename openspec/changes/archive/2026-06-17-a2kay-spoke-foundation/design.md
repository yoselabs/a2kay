## Context

a2kit 0.44.0 shipped the **internal spoke** (ADR-0029): `serve --internal-uds
PATH` stands up a `0600` UDS listener that shares the one `serve` runtime and
`SINGLETON` store handle with the public MCP/API listener, authed by
`TokenAuth(resolve=...)` against a consumer-owned live lease set. a2kit ships the
mechanism and hands two obligations back to the consumer: **own the lease table**,
and **serialize writes at the shared handle** (the spoke's write-serialization
caveat).

Current a2kay state that this design must fit:
- The stores (`GraphStore` / `SearchStore` / `AuditStore`) wrap a **single DuckDB
  connection**, explicitly "single-threaded by design", with a `transaction()`
  context issuing `BEGIN` / `COMMIT` on that one connection.
- Write verbs are `async def` (`entity.create/update/delete/move/convert/upload`,
  ontology/admin writes) whose bodies do file I/O **and** several sync store calls
  across `await` points.
- `serve` goes through `a2kit.run(build_app())`; a2kay already inherits the 0.44
  multiplex transparently (294 tests green on 0.44, no code change).

## Goals / Non-Goals

**Goals:**
- A first-party leased caller can write through a2kay verbs over the spoke, with
  the same dispatcher treatment as a public call, and the public edge untouched.
- a2kay owns a process-local lease registry (mint / revoke / resolve → scoped
  `Principal`); tokens never touch the vault.
- All writes are serialized at the shared store handle in short per-file
  transactions, so a job-write and an agent-write can never corrupt the store.
- Deploy/serve docs reflect the 0.44 multiplex (`/mcp` + `/api`) and the spoke.

**Non-Goals:**
- The job scheduler, real jobs, and minting leases "in anger" (next change).
- The job-side `ctx` wrapper over `a2kit.spoke.client` (next change).
- The filesystem watcher + change-event hook seam (separate change).
- Any change to a2kit (the substrate is sufficient as shipped).

## Decisions

### D1 — Register the spoke auth in `build_app`; the operator stands up the socket

`build_app` calls `app.auth(TokenAuth(resolve=registry.resolve))`. Standing up the
listener stays an **operator concern** (`serve --internal-uds PATH`) — a2kay does
not hardcode a socket path. This keeps the public MCP/API edge auth untouched
(a2kit mounts the `internal`-target spec only on the spoke listener).
*Alternative considered:* have a2kay auto-spawn the spoke unconditionally — rejected;
the spoke has no consumer yet (no scheduler), and forcing a socket on every serve
is surface a2kay doesn't need until the job change.

### D2 — Lease registry: a process-local live set, `secrets`-minted, scoped

A small `LeaseRegistry` (`src/a2kay/core/leases.py`) holds an in-memory
`dict[str, Principal]`. `mint(scopes, subject) -> token` generates a
`secrets.token_urlsafe(32)` token and inserts `Principal(subject=..., scopes=
frozenset(scopes), claims={}, issued_by="a2kay-runner")`. `revoke(token)` removes
it. `resolve(token) -> Principal | None` is the per-request closure handed to
`TokenAuth`. Jobs get a least-privilege scope (e.g. `frozenset({"jobs"})`); the
registry lives only in the serve process and is never serialized to disk.
*Alternative considered:* a persisted/DB-backed lease table — rejected; revocation
+ no-TTL come free from a live in-memory set (a2kit re-resolves per request), and
persistence would put tokens in the synced vault.

### D3 — Write serialization: one process-global async write-lock around the mutating span

Introduce a single `asyncio.Lock` (a `WriteGuard`, one per serve process, shared
across routers). The DuckDB-writing verbs acquire it (via a signature-preserving
`@serialized_write` innermost decorator) around their **whole mutating critical
section** — file write + store transaction + index update. This is necessary
precisely because the verbs are async over a single DuckDB connection: without
the lock, verb A can `await` mid-transaction and let verb B issue a second
`BEGIN` on the same connection. Per-verb-call (= per-file) acquisition gives the
spec's "short per-file transaction, release between units" for free: a long job
that writes N files takes the lock N times briefly, never once for its whole span.

**Scope of the guard (refined during apply):** within `serve` the *only*
concurrent writer to the shared DuckDB handle is the **EntityRouter** (its 6 write
verbs call `_reindex()` → graph DuckDB and `_search_update()` → search DuckDB).
The graph / search / meta routers are read-only. **Ontology** writes mutate
`.a2kay/` YAML + in-memory schemas, not the DuckDB handle, so they do not contend
on it and stay unguarded. **Admin** writes are `surfaces=("cli",)` — they run in a
separate `a2kay admin` process, which a per-process `asyncio.Lock` cannot
serialize anyway; cross-process single-writer is a deployment rule (don't run
`admin reindex` against a live `serve`), enforced by DuckDB's own file lock. So
guarding EntityRouter's 6 verbs fully discharges the obligation.

Reads stay lock-free: each read is a single synchronous store call with no `await`
inside, so it runs atomically on the event loop and cannot interleave a write
transaction.

*Alternatives considered:*
- *Lock inside the stores* — rejected; the transaction spans multiple store calls
  + file I/O, so a per-call lock is too granular to protect the critical section.
- *Ask a2kit for a dispatcher-level write-serialization stage* — rejected for now;
  out of scope, and a process-global lock in the consumer is the documented
  obligation a2kit deliberately left to us.

### D4 — Serve multiplex + deploy doc reconciliation

The container `CMD` (`a2kay serve --transport http ...`) is unchanged but now
multiplexes MCP under `/mcp` and the REST API under `/api`. Update `docs/deploy.md`
and the `Dockerfile` header comment for the new paths, document `--select` to
narrow, and document `--internal-uds PATH` as the (optional, off-by-default) spoke.
The image does **not** enable the spoke by default — there is no in-container job
runner yet.

## Risks / Trade-offs

- **[async-lock assumes verbs run on the event loop, not a threadpool]** → a2kay
  verbs are `async def`, which a2kit dispatches on the loop, so `asyncio.Lock` is
  correct. A task confirms a2kit does not offload these to a thread (which would
  require a `threading.Lock` instead). Verify before relying on it.
- **[lock contention starves public callers if a verb holds it during heavy work]**
  → the lock wraps only the local mutating span; jobs do heavy compute (whisper /
  LLM) in the job process *between* spoke verb calls, never while holding the lock.
  Each verb call is local file + DB + index only.
- **[two listeners, one connection — a read could observe an open write txn]** →
  reads are single atomic sync calls (no `await` mid-read) so they cannot run
  *inside* another coroutine's write transaction on the shared connection.
- **[spoke surfaced without a consumer]** → mitigated by D1: a2kay only registers
  the auth; the socket is opt-in via the operator flag and unused until the
  scheduler lands. The e2e test exercises the path directly.

## Migration Plan

1. Bump the a2kit floor to `>=0.44.0` (editable pin already resolves 0.44).
2. Add `LeaseRegistry` + `WriteGuard`; register `TokenAuth` and wrap write verbs.
3. Update `Dockerfile` comment + `docs/deploy.md` for `/mcp` + `/api` + spoke.
4. No data migration; no rollback concern (additive; public surfaces unchanged).

## Open Questions

- Final scope name for job leases (`"jobs"` vs a finer per-job-type scope) — settle
  when the scheduler defines job kinds; `"jobs"` is the least-privilege placeholder.
- Whether `WriteGuard` should also cover the multi-file `move`/`convert` verbs as a
  single acquisition (yes — they mutate two files in one logical op; one
  acquisition keeps them atomic).
