## Context

`a2kay-spoke-foundation` shipped the spoke: a leased first-party caller can invoke
a2kay's canonical verbs over a `0600` UDS, writing through the one single-writer
core. The remaining gap is the **consumer**: jobs.

Current job path (`services/jobs/`, `jobsdk.py`):
- `run_job` (CLI/`admin`, a separate process) spawns `python -m a2kay.jobsdk <job>`.
- `jobsdk.run_job_file` calls `build_components(...)` → opens graph/search/audit
  DuckDBs **read-write** in the subprocess, then builds `JobContext` (`DirectCtx`)
  over the real routers.
- Under a live `serve` holding the DuckDB, that second RW open lock-conflicts.

The lease registry lives in the **serve process memory**, so a separate
`admin run_job` process cannot mint into it. Therefore loopback jobs must be
spawned **from within serve** (the future scheduler). This change delivers the
mechanism + a first real job, proven by a test that mimics serve; it does not add
an autonomous trigger.

## Goals / Non-Goals

**Goals:**
- A job spawned under a live serve writes/reads through the spoke with no DB open
  in the subprocess and no lock conflict.
- The job-facing `ctx` API and return shapes are identical in both modes, so a
  job's `run(ctx)` is unchanged whether Direct or Loopback.
- The standalone `admin run_job` path stays exactly as-is.
- Lease lifecycle is mint-before / revoke-after, even on failure/timeout.

**Non-Goals:**
- Autonomous scheduling (time/event triggers), the change-event hook seam, durable
  run history — the follow-on `a2kay-job-scheduler`.
- Wiring `--internal-uds` into `serve`/`build_app` (the scheduler that consumes the
  spawner will own that). The spawner takes the socket path as a parameter.
- Async jobs (still v0.1 sync).

## Decisions

### D1 — Dual-mode dispatch by environment, decided in `jobsdk`

`jobsdk.run_job_file` checks for `A2KAY_SPOKE_UDS` + `A2KAY_SPOKE_TOKEN`:
- present → build `LoopbackCtx` (no `build_components`, no store open);
- absent → existing `DirectCtx` path (build components in-process).

Env-based (not a flag) because the subprocess boundary already carries config via
env (`A2KAY_VAULT` / `A2KAY_CONFIG`), and the spawner is the only thing that sets
the spoke vars. *Alternative considered:* always loopback — rejected; the
standalone `admin run_job` (no live serve, nothing listening on a socket) must
still work, so DirectCtx stays the default.

### D2 — `LoopbackCtx`: same surface, spoke backend, re-hydrated returns

`LoopbackCtx` exposes the identical methods as `DirectCtx` (`read/exists/list/
create/update/delete/move`, `graph.backlinks/broken_refs/walk`, `llm`). Each maps
to a canonical verb over the spoke: `read → entity_read`, `create → entity_create`,
`graph.backlinks → graph_backlinks`, etc. `a2kit.spoke.client(...).invoke(name,
**kwargs)` is **synchronous** (httpx.Client), which matches v0.1 sync jobs — no
`asyncio.run` wrapping (unlike DirectCtx, which drives async routers).

`invoke` returns the verb's decoded JSON (a dict). To keep return shapes identical
to DirectCtx (which returns pydantic models with attribute access like
`.body`, `.frontmatter`), `LoopbackCtx` **re-hydrates** each result into the same
response model via a verb→model map (`entity_read → EntityRead`, …). Unmapped
verbs return the raw dict. This preserves `ctx.read(...).frontmatter["title"]`
semantics (frontmatter stays a dict; the model wrapper restores attribute access).
*Alternative considered:* return a recursive `SimpleNamespace` — rejected; it would
turn dict-valued fields (`frontmatter`) into namespaces and break `["key"]` access.

### D3 — `JobSpawner`: owns the lease lifecycle, socket path injected

`JobSpawner(layout, leases)` with `run(name, *, spoke_uds) -> JobRunResult`:
1. resolve + trust-check the job (reuse the existing `_find` / `TrustStore` path);
2. `token = leases.mint(scopes={"jobs"}, subject=f"job:{name}")`;
3. spawn `python -m a2kay.jobsdk <job>` with the child env plus
   `A2KAY_SPOKE_UDS=spoke_uds`, `A2KAY_SPOKE_TOKEN=token`;
4. enforce `timeout_seconds`, parse the result line (reuse runner helpers);
5. **`finally: leases.revoke(token)`** — revoked on success, failure, or timeout.

The socket path is a `run(...)` parameter rather than baked into `build_app`,
because `--internal-uds` is a serve-time flag unknown at app-build time; the
scheduler (in serve) holds it and passes it through. *Alternative considered:* a
new in-serve MCP/API trigger verb — deferred to the scheduler; the spawner is the
unit, exercised directly by tests here.

### D4 — `ctx.llm` stays local, without opening stores

In loopback mode a job that `needs: ["llm"]` still resolves its provider **in the
subprocess** (heavy compute does not loop back). The provider needs only the
registry path, obtained from a cheap `VaultLayout.resolve(...)` (env-derived) —
**not** `build_components`, so no DuckDB is opened. Schemas/validation are the
core's job over the spoke, so the subprocess needs none.

## Risks / Trade-offs

- **[response-shape drift between Direct and Loopback]** → the verb→model
  re-hydration map is covered by a test asserting a loopback `ctx.read` exposes the
  same attributes/values as a direct one. Unmapped verbs fall back to raw dict
  (documented).
- **[leaked live lease if the spawner crashes between mint and revoke]** → revoke
  is in `finally`; a test asserts revocation after both failure and timeout. (Process
  death of serve itself drops the whole in-memory registry, so no durable leak.)
- **[the spoke only projects API-surface verbs]** → `entity_*` and `graph_*` are
  default-LISTED on the API surface, so reachable; `admin` is CLI-only and not on
  the spoke, which is correct (jobs must not call operator verbs).
- **[two RW opens during the test]** → the loopback test stands up the spoke over a
  held runtime (like the spoke e2e) and asserts the subprocess never opens the DB
  (no second connection), proving the conflict is gone.

## Open Questions

- Identity of the first real job: a minimal but genuine writeback (e.g. a
  "profile-touch" that reads an entity and updates a field) vs profile-regen-lite.
  Pick the smallest job that exercises read+write over the spoke; richer jobs come
  with the scheduler.
- Whether `LoopbackCtx` should surface typed errors from the spoke (a `SpokeError`
  carrying the dispatcher's typed-error envelope) as a2kay's own error types —
  v0.1 may pass the `SpokeError` through; richer mapping can follow.
