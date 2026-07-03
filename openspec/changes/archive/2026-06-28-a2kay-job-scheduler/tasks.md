## 0. Prerequisite — a2kit on-serve service hook (gating, separate a2kit change)

- [x] 0.1 Landed in a2kit: App-registered on-serve services (`serve_services` ClassVar) run as concurrent tasks inside `async with runtime:`, each passed a `ServeContext(internal_uds, transport)`; invoked ONLY by `serve` (never CLI). Shipped as **ADR-0030, a2kit v0.45.0** with the exact D1 API (`a2kit.ServeContext` frozen dataclass + `App.serve_services` ClassVar). a2kay's pin floor bumped to `a2kit>=0.45.0` (editable path already resolves the 0.46.0 checkout).
- [x] 0.2 Confirmed against shipped a2kit: `from a2kit import ServeContext` imports with fields `(internal_uds, transport)`; services are serve-only. Final shape matches D1 exactly — no reconciliation needed.

> **Design refinement discovered during apply (D3):** run history is deliberately
> **NOT** a `build_components` store. The standalone `DirectCtx` job subprocess
> (`jobsdk._build_direct_ctx`) re-runs `build_components`, so any store opened there
> is also opened in the child — putting `runs.duckdb` in that set makes parent and
> child collide on a single-writer DuckDB file. Instead, recording lives at the
> **orchestration boundary** and the handle is short-lived where it must coexist
> with a `DirectCtx` child: `run_job` opens its own handle (or takes an injected
> one) and records **after** the child exits; `admin.job_status` opens transiently
> (open-read-close); the scheduler opens and holds its own handle for serve's
> lifetime (its jobs are loopback, so the child never opens `runs.duckdb`). This
> keeps `execute_job_subprocess` a pure exec-and-parse kernel and the `JobSpawner`
> signature unchanged.

## 1. Durable run history — `RunHistoryStore` (tests first)

- [x] 1.1 Write `tests/services/jobs/test_history.py`: `RunHistoryStore.open(tmp/runs.duckdb)` appends one row per `record(result, started_at, finished_at)`; `last(name)` returns the most recent row (status/duration/result/error/timestamps); `last_run_at(name)` returns the latest finish time or None; a fresh store returns None for an unknown job; reopening the same file preserves rows (durability).
- [x] 1.2 Add `src/a2kay/core/layout.py::runs_db` property (`derived_root/runs.duckdb`).
- [x] 1.3 Add `src/a2kay/services/jobs/history.py::RunHistoryStore` (mirror `AuditStore`: `open(path)`, schema DDL, append-only INSERT, `last`/`last_run_at` SELECT, `RunRow` dataclass). `_json_fallback` lifted to shared `core/json_util.py` (a2lint RG001/RG002).

## 2. Wire history into the run path, replace `_LAST_RUN` (tests first)

- [x] 2.1 Update `tests/services/jobs/test_runner.py`: a run is recorded via the store; a second store handle over the same file still sees prior runs (assert durability through `run_job`).
- [x] 2.2 Remove the in-memory `_LAST_RUN` and the module-level `job_status`; keep `execute_job_subprocess` a pure exec-and-parse kernel; have `run_job` record the outcome to a `RunHistoryStore` (an injected handle, else its own opened on `layout.runs_db` and closed). Run history is intentionally **not** a `build_components` store (see refinement above).
- [x] 2.3 Update `routers/admin.py::job_status` to read `RunHistoryStore.last(name)` via a transient open (was `job_status_svc`); keep the `JobStatusReport` surface unchanged.

## 3. Schedule parsing + due check (tests first)

- [x] 3.1 Write `tests/services/jobs/test_schedule.py`: `parse_interval("30s"/"15m"/"6h"/"1d")` → timedelta; bad strings return None; cron-like strings are recognized-as-unsupported (`is_cron_like`, not treated as an interval); `is_due(interval, last_run_at, now)` is True when `last_run_at is None` or `now - last_run_at >= interval`, else False.
- [x] 3.2 Add `src/a2kay/services/jobs/schedule.py::parse_interval` + `is_cron_like` + `is_due` (stdlib only).

## 4. The scheduler service (tests first)

- [x] 4.1 Write `tests/services/jobs/test_scheduler.py`: drive one scheduler tick with a fake clock + a stub spawner. Assert (a) a due job with a `schedule` is dispatched once; (b) a job with no `schedule` is never dispatched; (c) a job already in flight is skipped (no double-dispatch); (d) when `ctx.internal_uds is None` the service returns without dispatching; (e) dispatch is routed through an executor (the blocking call runs off the loop thread); (f) each completed run is recorded in the history store.
- [x] 4.2 Add `src/a2kay/services/jobs/scheduler.py`: `make_scheduler_service(components) -> async def service(ctx)` that returns early if `ctx.internal_uds is None`, else opens its own `RunHistoryStore`, builds `JobSpawner(layout, leases)`, and runs the poll loop (`JobScheduler.run_forever` → `tick` + sleep; `discover` + `is_due` against `RunHistoryStore.last_run_at`, off-loop `run_in_executor` dispatch, in-memory in-flight `set[str]` overlap suppression, record on completion). `tick`/`drain` factored so tests can drive one tick without the infinite loop.

## 5. serve wiring — register the scheduler service (gated on task 0)

- [x] 5.1 Extended `tests/test_app.py`: `app_from_components(c)` registers exactly one on-serve service on the App's `serve_services`; identity proven by driving it with a no-spoke `ServeContext` stand-in (`internal_uds=None` → returns at once, inert).
- [x] 5.2 In `app.py::app_from_components`, registered `make_scheduler_service(c)` on the `_Kay.serve_services` ClassVar (a2kit ADR-0030). `build_app`/`__main__` unchanged — a2kit's `serve` invokes the service inside its runtime lifecycle; CLI verbs never do.

## 6. e2e proof (serve → scheduler → spoke → core)

- [x] 6.1 Write `tests/test_scheduler_e2e.py` (mirror `test_job_loopback_e2e`/`test_spoke`): build components + app, stand up the spoke over a tmp `0600` UDS with the runtime held, trust the vault, drop a scheduled job with a tiny `schedule` (`"1s"`), drive the scheduler's `tick`/`drain` directly with a `ServeContext(internal_uds=uds)` while the spoke serves, and assert: the job fired through the spawner, its `ctx` write landed in the core (parent read), a history row was recorded, the lease was revoked, and the subprocess opened no store of its own (success while the parent holds the DB).
- [x] 6.2 The scheduled job is written inline in the e2e (the e2e's fixture, not a shipped sample) — a bundled near-duplicate of `loopback_proof.py` trips a2lint RG001 (normalized-body match) and ships redundant code, so it is deliberately not added.

## 7. Verification

- [x] 7.1 Whole-codebase `make check` green (ruff + ty + a2lint + pytest), per AGENTS.md §1 — no carve-outs. (345 passed, 2 opt-in skips.)
- [x] 7.2 `openspec validate a2kay-job-scheduler --strict` clean.
