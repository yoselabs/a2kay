## Why

a2kay jobs run as subprocesses (`python -m a2kay.jobsdk <job>`), and the
subprocess harness calls `build_components(...)` — which opens the
graph/search/audit DuckDBs **read-write inside the subprocess**. Standalone
(`a2kay admin run_job` with no server) that is fine. But under a live `serve`
that already holds the single-writer DuckDB, a second read-write open from the
job subprocess **lock-conflicts** with the core. This is exactly the gap a2kit's
internal spoke (shipped in `a2kay-spoke-foundation`) exists to close: a
first-party job must funnel its reads/writes **back through the one core process**
over the spoke, not open its own store.

This change makes jobs spawned from within `serve` loop back over the spoke. It
is the payoff of the spoke foundation — the first real consumer.

## What Changes

- **New `LoopbackCtx`** — a `JobContext` variant with the **same** job-facing API
  (`ctx.read/create/update/delete/move`, `ctx.graph.*`, `ctx.llm`) but backed by
  `a2kit.spoke.client(sock, token)`: each call invokes the matching canonical verb
  (`entity_read`, `entity_create`, …) over the UDS and re-hydrates the response
  into the same model shape `DirectCtx` returns. `ctx.llm` stays **local** in the
  subprocess — heavy compute (LLM, transcription) does not loop back.
- **New in-serve `JobSpawner`** — mints a lease on the shared `LeaseRegistry`,
  spawns `python -m a2kay.jobsdk <job>` with `A2KAY_SPOKE_UDS` +
  `A2KAY_SPOKE_TOKEN` in the child env, enforces `timeout_seconds`, and revokes
  the lease on exit. This is the kernel a future scheduler calls; it does not add
  an autonomous trigger here.
- **jobsdk dual-mode dispatch** — if the spoke env vars are present, the harness
  builds `LoopbackCtx` (**no** `build_components`, **no** DB open); otherwise it
  keeps the existing in-process `DirectCtx` for the standalone `admin run_job`
  path (no live serve).
- **A first real job** demonstrating writeback over the spoke while `serve` holds
  the DB (reads context via `ctx`, writes via `ctx`, lands with no lock conflict).
- `admin.run_job` (CLI / `DirectCtx`) keeps working unchanged for the standalone
  case.

Out of scope (follow-on `a2kay-job-scheduler`): autonomous time/event scheduling,
the change-event hook seam, durable run history.

## Capabilities

### New Capabilities
*(none — this extends the existing job runtime)*

### Modified Capabilities
- `job-runtime`: the job `ctx` becomes **dual-mode** — in-process `DirectCtx`
  (standalone) or spoke-backed `LoopbackCtx` (under a live serve) — selected by
  the presence of spoke env vars; and a new in-serve `JobSpawner` mints/revokes a
  lease and passes the spoke coordinates to the subprocess.

## Impact

- **Code:** `src/a2kay/services/jobs/ctx.py` (add `LoopbackCtx` alongside the
  existing `JobContext`/`DirectCtx`); `src/a2kay/jobsdk.py` (env-based dispatch);
  a new `src/a2kay/services/jobs/spawner.py` (`JobSpawner`); a first job under the
  bundled jobs; tests.
- **Dependencies:** a2kit `>=0.44.0` (`a2kit.spoke.client`) — already pinned.
- **Consumers:** the future `a2kay-job-scheduler` constructs a `JobSpawner` with
  the serve's `LeaseRegistry` + `--internal-uds` path and drives it on a schedule.
- **Security:** the lease is minted per run and revoked on exit; the token is
  passed only via the child process env, never written to the vault.
