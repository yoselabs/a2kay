## Context

`a2kay-job-loopback` shipped `JobSpawner(layout, leases).run(name, *, spoke_uds)`
— a job runs as a loopback subprocess under a minted lease, writing back through
the one single-writer core. It has no caller yet.

a2kay delegates its whole CLI/serve lifecycle to `a2kit.run(build_app())`
(`__main__.py`). a2kit owns `serve`; `serve_process` (a2kit
`packages/serve.py:161`) runs the public listener and — when `--internal-uds` is
set — a co-resident `0600` UDS spoke, both under **one** `async with runtime:`
(`_serve_with_spoke`, line 212). The `uds_path` and the gather of listeners live
inside that block.

Two facts from reading a2kit 0.44 drive this design:

1. **No serve-scoped eager hook.** `App(lifespan=)` / `Router.lifespan` were
   removed in 0.43. The only remaining lifecycle hook, `Router.__aenter__`, is
   **lazy + dispatch-scoped**: it fires on the first dispatch of one of that
   router's tools. A plain CLI verb (`a2kay entity read`) *is* a dispatch, so a
   scheduler hung off a router would run in CLI mode; and in serve mode it would
   not start until some tool was called. Wrong primitive.
2. **The bound `internal_uds` is not exposed to app code** — a2kit threads it
   into `_serve_with_spoke` and stores it nowhere reachable.

Job metadata already carries `schedule: str | None` and `triggers: tuple[...]`
(`manifest.py::JobMeta`), and run outcomes today live in a process-local
`_LAST_RUN` dict (`runner.py`) that `job_status` reads.

## Goals / Non-Goals

**Goals:**
- Under `serve --internal-uds PATH`, fire each job whose `schedule` is due via
  `JobSpawner`, on the serve loop, with the spoke path injected.
- Never start the scheduler for a CLI verb, and never when `--internal-uds` is
  absent.
- Survive restarts: run outcomes are durable, and `job_status` reads them.
- The scheduler must not block the spoke (the spawner is blocking → run it off
  the loop), and must not stack overlapping runs of the same job.

**Non-Goals:**
- **Event triggers** (`JobMeta.triggers`) and the post-commit ChangeEvent seam —
  the follow-on `a2kay-change-events` (also the base `a2kay-daemon` consumes).
  This change ships **time** triggers only.
- Cron expressions (interval form only in v0.1), per-job dependency graphs,
  distributed/locked scheduling across multiple serve processes, catch-up of
  missed runs while serve was down (we record enough to add catch-up later, but
  v0.1 only avoids *double*-firing).
- Async jobs (still v0.1 sync).

## Decisions

### D1 — Prerequisite a2kit hook: App-registered on-serve services (the ask)

a2kit gains a way for an `App` to register **on-serve services** that
`serve_process` runs as concurrent tasks *inside* the serve runtime lifecycle,
and a context object carrying the bound `internal_uds`. Precise minimal shape
(to be landed in a2kit, mirroring the ADR-0029 spoke co-evolution):

```python
@dataclass(frozen=True)
class ServeContext:
    internal_uds: str | None          # the bound --internal-uds path, or None
    transport: str                    # "stdio" | "http"

# App registers services (subclass ClassVar, consistent with routers=/providers=):
class MyApp(a2kit.App):
    serve_services = (my_service,)    # each: async def (ctx: ServeContext) -> None

# a2kit serve_process / _serve_with_spoke, inside `async with runtime:`:
#   tasks = [svc(ServeContext(internal_uds=uds_path, transport=transport)) for svc in app.serve_services]
#   await asyncio.gather(*listeners, *tasks)   # cancelled on shutdown
```

Properties that make this the right primitive:
- **Serve-scoped:** only `serve_process` invokes services; no CLI verb does — so
  CLI mode never starts the scheduler. This is the isolation the design requires.
- **Eager:** services start when serve starts, not on first tool dispatch.
- **Path exposure:** `ctx.internal_uds` hands the scheduler its `spoke_uds`.
- **Shared lifecycle:** services run under the same `async with runtime:` /
  `SINGLETON` store as the listeners, and are cancelled on shutdown.

a2kay registers exactly one service: the scheduler. This a2kay change **gates**
on that a2kit release (`pyproject` pin bumped when it lands). *Alternative
considered:* a2kay owns its own `serve` command wrapping `serve_process` —
rejected: it reimplements serve dispatch and couples a2kay to a2kit's private
`_serve_with_spoke`; putting the hook in a2kit (which we own) is strictly cleaner.

### D2 — The scheduler service: a poll loop, spawner off the loop, overlap-suppressed

The registered service is `async def scheduler_service(ctx)`:
- if `ctx.internal_uds is None`, return immediately (no spoke → nothing to drive);
- else build `JobSpawner(layout, leases)` over the serve process's shared
  `LeaseRegistry` (a2kay already holds these in `Components`; the service closes
  over them — see D5 wiring), then loop:
  - every **tick** (a fixed small interval, e.g. 30 s), `discover(jobs_dir)` and
    for each valid job with a `schedule`, ask `_is_due(job, last_run_at, now)`;
  - for each due job **not already running**, dispatch
    `JobSpawner.run(name, spoke_uds=ctx.internal_uds)` via
    `loop.run_in_executor(None, ...)` so the blocking subprocess never stalls the
    spoke (mirrors the loopback e2e), and record the run on completion.

**Overlap suppression:** an in-memory `set[str]` of in-flight job names; a due job
already in the set is skipped this tick (logged). The set is process-local and
that is correct — a serve process is the single scheduler for its vault.

`now` is read with `asyncio`/`time` at tick (scheduler code runs at real serve
time; the workflow-script clock ban does not apply here). *Alternative
considered:* one `asyncio.sleep(per_job_delay)` task per job — rejected; a single
poll loop is simpler, bounded, and trivially supports overlap suppression.

### D3 — Durable run history: a single-writer `RunHistoryStore`, replacing `_LAST_RUN`

A new `services/jobs/history.py::RunHistoryStore`, a DuckDB sidecar mirroring
`AuditStore.open(path)` at `layout.runs_db` (`derived_root/runs.duckdb`). One row
per run:

```
job_runs(name TEXT, status TEXT, duration_ms INTEGER,
         result JSON, error TEXT,
         started_at TIMESTAMP, finished_at TIMESTAMP, schema_version INTEGER)
```

- `record(JobRunResult, *, started_at, finished_at)` INSERTs (append-only).
- `last(name) -> RunRow | None` and `last_run_at(name) -> datetime | None` read the
  most recent row (the scheduler's due check + `job_status`).

Recording lives at the **orchestration boundary**, not inside
`execute_job_subprocess` (which stays a pure exec-and-parse kernel): `run_job`
records the outcome after the child exits, and the scheduler records the
spawner's result. `admin.job_status` reads `RunHistoryStore.last(name)`.

**Why run history is deliberately NOT a `build_components` store** (refined
during apply): the standalone `DirectCtx` path runs the job in a child that
*re-invokes* `build_components` (`jobsdk._build_direct_ctx`), so every store
`build_components` opens is also opened in the child. Putting `runs.duckdb` there
makes parent and child collide on a single-writer DuckDB file. So the handle is
kept short-lived wherever it must coexist with a `DirectCtx` child: `run_job`
opens its own handle (or takes an injected one) and records **after** the child
exits; `admin.job_status` opens transiently (open-read-close). The **scheduler**
opens and holds its own handle for serve's lifetime — safe because its jobs are
**loopback** (the child funnels through the spoke and never opens `runs.duckdb`),
so serve is the single writer. The documented single-RW-owner rule still holds.
*Alternative considered:* reuse `activity_db`/`audit_db` — rejected; run history
is its own concern with its own row shape and retention, and a dedicated file
keeps `job_status` queries cheap.

### D4 — `schedule` is an interval in v0.1

`JobMeta.schedule` is parsed as a duration: `"30s"`, `"15m"`, `"6h"`, `"1d"`
(stdlib parse, no dep). `_is_due(job, last_run_at, now)` is
`last_run_at is None or now - last_run_at >= interval`. A first-seen job (no prior
run) is due immediately. Unparseable `schedule` → the job is skipped by the
scheduler and surfaced as invalid (it still runs fine via manual `admin run_job`).
Cron strings are recognized-but-deferred (logged as unsupported), reserving the
field for `a2kay-change-events`/v0.2. *Alternative considered:* full cron now —
rejected as scope; intervals cover the personal-vault cases (hourly digests,
nightly profile regen).

### D5 — Wiring the shared registry/layout into the service without import cycles

`build_components` already constructs `leases: LeaseRegistry` and `layout`. The
scheduler service is built from `Components` (a factory
`make_scheduler_service(components) -> async def service(ctx)`), and
`app_from_components` registers it on the App's `serve_services`. So the service
closes over the **same** `LeaseRegistry` the spoke's `TokenAuth` resolves against
(leases minted by the spawner validate over the spoke) and the **same** single
`RunHistoryStore`. Trust gating is unchanged — the spawner already refuses
untrusted vaults, so an untrusted vault serves normally and fires nothing.

## Risks / Trade-offs

- **[gated on an a2kit release]** → the change is fully designed against the D1
  hook; `tasks.md` lists landing the a2kit hook as the explicit prerequisite. If
  the hook's final shape differs, only D1's wiring (the service registration)
  changes, not D2–D4.
- **[a slow/hung job blocks its own next run, not the spoke]** → off-loop executor
  keeps the spoke responsive; overlap suppression means a long job simply skips
  ticks until it finishes. A runaway job is bounded by its own `timeout_seconds`
  (spawner enforces it).
- **[double-fire across a restart]** → durable `last_run_at` means a job that ran
  just before shutdown is not immediately re-fired on the next boot (its interval
  has not elapsed). True missed-run catch-up is deferred; we record enough to add
  it later.
- **[executor thread pool saturation if many jobs are due at once]** →
  personal-vault scale is a handful of jobs; the default executor is sufficient.
  A bounded scheduler-owned pool can come with the scheduler's v0.2 growth.
- **[two store handles on `runs.duckdb` (serve + a stray `admin run_job`)]** →
  append-only INSERTs and the existing single-RW-owner deployment rule; the
  scheduler only writes from within serve, so this is the same posture as the
  other sidecars.

## Open Questions

- Tick granularity (30 s default) vs. honoring sub-tick schedules — v0.1 rounds to
  the tick; fine for interval schedules ≥ the tick.
- Whether `job_status` should expose run *history* (last N) or only the latest —
  v0.1 keeps the latest-only surface; the store holds the history for a later
  `job_history` verb.
