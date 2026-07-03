## Why

`a2kay-job-loopback` shipped the `JobSpawner` — the kernel that runs a job as a
loopback subprocess under a minted lease — but nothing drives it yet. It is a
mechanism with no caller. Two gaps remain before jobs run on their own:

- **No serve owner.** The spawner needs the spoke socket path (`spoke_uds`) and a
  live `LeaseRegistry`. Both exist only inside a running `serve`, but `serve`
  doesn't stand up the internal spoke or construct a spawner today — a2kay just
  delegates to `a2kit.run(build_app())`, and `--internal-uds` is unused.
- **No trigger, no memory.** Jobs declare a `schedule` in their metadata
  (`JobMeta.schedule` is already parsed), but nothing fires on it. And run
  outcomes live in a process-local `_LAST_RUN` dict, so `job_status` forgets
  every run when `serve` restarts and a scheduler could never catch up or skip.

This change makes a2kay's `serve` an autonomous job host: it stands up the
internal spoke, owns the scheduler, fires time-due jobs through the spawner, and
remembers every run in a durable store.

## What Changes

- **serve wiring (gated on a small a2kit hook)** — a2kit 0.44 exposes no
  serve-scoped, eager background-task hook (the only lifecycle hook,
  `Router.__aenter__`, is *dispatch*-scoped — it would fire in plain CLI mode and
  not at serve start), and it does not surface the bound `--internal-uds` path to
  app code. So this change depends on a new a2kit capability: an App-registered
  **on-serve service** that a2kit launches as a concurrent task inside
  `serve`'s shared `async with runtime:` and hands a context carrying the bound
  `internal_uds`. It is invoked **only** by `serve` (never by CLI verbs) and
  **only** when `--internal-uds` is set. a2kay registers its scheduler as that
  service. (Same co-evolution as the spoke itself, ADR-0029.) Without
  `--internal-uds`, and in all CLI invocations, serve behaves exactly as today —
  no scheduler.
- **time-based triggers** — the scheduler reads each job's `schedule` (interval
  form in v0.1; cron deferred) and fires due jobs via
  `JobSpawner.run(name, spoke_uds=...)`. The spawner is blocking, so each run is
  dispatched **off the loop in an executor** so the spoke keeps serving (mirroring
  the loopback e2e). Overlapping runs of the same job are skipped, not stacked.
- **durable run history** — a new single-writer `RunHistoryStore` (a DuckDB
  sidecar, mirroring `AuditStore`) records one row per run (name, status,
  duration, result/error, started/finished timestamps). `job_status` reads it, so
  outcomes survive a restart; the scheduler reads last-run times to decide what is
  due. Replaces the in-memory `_LAST_RUN`.

Out of scope (named follow-ons):
- **`a2kay-change-events`** — the post-commit ChangeEvent seam (entity write path
  as event source; subscribers enqueue jobs) that powers *event*-triggered jobs
  (`JobMeta.triggers`). It is a distinct seam touching the core write path and is
  also the foundation `a2kay-daemon` consumes; it earns its own change. This
  scheduler ships **time** triggers only.
- **`a2kay-daemon`** — the filesystem watcher (an event *source* for the seam above).
- Remote exposure / multi-tenant scheduling, cron expressions, per-job dependency
  graphs, distributed/locked scheduling across multiple serve processes.

## Capabilities

### New Capabilities
- `job-scheduler`: serve stands up the internal spoke and runs an in-process
  scheduler that fires time-due jobs through the loopback spawner, off the event
  loop, with overlap suppression.

### Modified Capabilities
- `job-runtime`: run outcomes become durable — a `RunHistoryStore` replaces the
  process-local `_LAST_RUN`, so `job_status` survives a `serve` restart and the
  scheduler can read last-run times.

## Impact

- **Code:** `src/a2kay/__main__.py` / `src/a2kay/app.py` (serve startup hook that
  launches the scheduler when `--internal-uds` is set); new
  `src/a2kay/services/jobs/scheduler.py`; new
  `src/a2kay/services/jobs/history.py` (`RunHistoryStore`); `runner.py` (write
  outcomes to the store instead of `_LAST_RUN`); `core/layout.py` (a `runs_db`
  path); `routers/admin.py` (`job_status` reads the store).
- **Dependencies:** a new a2kit release exposing the **on-serve service hook +
  `internal_uds` context** described above (the prerequisite this change gates
  on; spec'd precisely in `design.md` D1). No new third-party deps (interval
  parsing is stdlib).
- **Consumers:** the deferred `a2kay-change-events` change adds event triggers to
  the same scheduler; `a2kay-daemon` feeds that seam.
- **Behavior:** a vault must be **trusted** for the scheduler to run its jobs
  (the spawner already enforces this); an untrusted vault serves normally but
  fires nothing.
