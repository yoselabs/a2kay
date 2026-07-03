## Why

a2kay's backing stores (graph / search / audit DuckDBs) are **single-writer per
process**: exactly one process may hold them read-write. Background jobs
(transcription, enrichment, profile regen) run as sandboxed subprocesses and
must persist their results by calling a2kay's own verbs back into the one core
process — they cannot open a second writer, and they must not authenticate
through the public network edge to do first-party work.

a2kit 0.44.0 shipped the substrate for exactly this (the **internal spoke**,
ADR-0029): a co-resident `serve --internal-uds PATH` listener over a `0600` Unix
domain socket, authed by a revocable lease (`TokenAuth`), sharing the one runtime
and store handle. a2kit ships the mechanism; **a2kay must own the lease table and
discharge the write-serialization obligation** before any job can safely write.
This change stands up that foundation. It ships nothing user-facing on its own —
it is the keystone the job scheduler and the watcher build on.

## What Changes

- **New:** an a2kay-owned, in-process **lease registry** — mint a lease (token →
  `Principal` with least-privilege scopes) when a job is spawned, revoke it when
  the job exits, and `resolve(token) -> Principal | None` per request. The table
  (and its tokens) live in the serve process only, never in the synced vault.
- **New:** `build_app` registers the registry via `app.auth(TokenAuth(resolve=...))`
  so first-party callers over the spoke dispatch as scoped actors, while the
  public MCP/API edge auth is untouched.
- **New:** a **single-writer serialization** guard at the shared `SINGLETON`
  store handle. With the spoke listener co-resident, a job-write and an
  MCP-agent-write hit the one DuckDB handle concurrently; a2kay serializes all
  writes (single async write-lock / write-task) and keeps each write a short,
  per-file transaction, so a long-lived lease never holds the writer. This
  discharges a2kit's explicit consumer obligation.
- **BREAKING (operator-facing):** adopt a2kit 0.44's reconciled `serve`. `serve
  --transport http` now multiplexes **MCP under `/mcp` and the REST API under
  `/api`** (was MCP-only at the root); narrow with `--select 'surface=mcp'`.
  `--internal-uds PATH` adds the spoke. Update `Dockerfile` and `docs/deploy.md`
  for the new paths and document the spoke.
- Pin the a2kit floor to `>=0.44.0`.

Out of scope (explicit follow-on changes): the job scheduler and first real job,
the job-side `ctx` wrapper over `a2kit.spoke.client`, and the filesystem watcher
+ change-event hook seam.

## Capabilities

### New Capabilities
- `job-spoke`: a2kay stands up the internal spoke for first-party jobs — owns the
  lease registry (mint/revoke/resolve → scoped `Principal`), registers it as the
  spoke's `TokenAuth`, guarantees the spoke is non-public and `0600`, and
  serializes all writes at the single shared store handle in short per-file
  transactions.

### Modified Capabilities
- `offline-deployment`: the served container now exposes the 0.44 multiplex (MCP
  `/mcp` + API `/api`) and may add the internal spoke via `--internal-uds`; the
  image/deploy docs reflect the new paths.

## Impact

- **Code:** `src/a2kay/app.py` (register `TokenAuth`); a new lease-registry module
  (`src/a2kay/core/leases.py`); a write-serialization guard around the store
  handle shared by `GraphStore` / `SearchStore` / `AuditStore`; `Dockerfile` +
  `docs/deploy.md` path/flag updates.
- **Dependencies:** a2kit `>=0.44.0` (`a2kit.spoke`, `TokenAuth`, reconciled
  `serve`).
- **Consumers:** the future job scheduler dials `a2kit.spoke.client(sock, token)`
  and invokes verbs by canonical name (`entity_update`, …); this change makes that
  path authenticatable and write-safe but does not yet drive it.
- **Security:** lease tokens are process-local and never written to the vault; the
  spoke is off-host-unreachable (UDS) and `0600`.
