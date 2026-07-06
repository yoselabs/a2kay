# Serve runs the job runtime by default

## Why

a2kay ships a **complete job runtime that never runs**. `attachment-projection`
(and the `change-events` / `job-scheduler` / `job-spoke` changes) shipped the
whole machinery — an N-subscriber `ChangeEvent` bus, a scheduler with reactive
*and* interval triggers, the loopback spoke + job `ctx`, `graph.pending()`, and
three scheduled bundled jobs (`intro-regen 1d`, `profile-regen 1d`,
`project-attachment 1h`) — all unit/e2e-proven.

But the scheduler is inert unless `serve` is started with `--internal-uds`
(`scheduler.py`: `make_job_trigger_service` returns immediately when
`ctx.internal_uds is None`), and the shipped `Dockerfile` CMD omits the flag. The
Dockerfile even says so: line 12, *"CMD to opt in once a runner exists."* The
runner now exists. So the last mile is turning it on — and proving the shipped
serve entrypoint (not a test stand-in) actually drives jobs.

Two gaps:

1. **The shipped serve does not enable the spoke**, so no bundled job ever fires
   in a real deployment. `deploy.md` currently states "no in-container job runner
   yet."
2. **No integration test drives the real on-serve service.** Every job e2e
   constructs `JobScheduler` directly against a `_ServeContext` stand-in
   (`test_scheduler_e2e.py` et al.) "because the hook is gated in a2kit" — nothing
   exercises the actual `runtime.serve_services[0]` the shipped `serve` invokes.

Enabling this is safe by construction: the **trust gate is independent of the
spoke**. `JobSpawner.run` → `resolve_trusted_record` refuses untrusted vaults
*before* spawning (`runner.py`), and `TrustStore.is_trusted` is true only when an
explicit grant exists AND the jobs-dir hash still matches (TOFU + hash-pin). So a
fresh/untrusted vault runs the scheduler loop but executes **nothing**.

## What Changes

- **Enable (shipped default).** The `Dockerfile` CMD passes `--internal-uds` at a
  container-local writable path, so the served image runs the scheduler out of the
  box. Update the line-12 comment. `deploy.md` replaces the "no runner yet"
  guidance with the real story: the runtime is on; jobs execute only once the
  operator trusts the vault (`admin trust_vault`); how to opt out.
- **Prove (the missing coverage).** A new integration test runs the **real
  registered `serve_services[0]`** with a2kit's real `ServeContext(internal_uds=…)`
  over a trusted vault, triggers a job **reactively** (a real `create` publishes a
  matching `ChangeEvent`), and asserts the job fired through the spoke into the
  single-writer core. A second variant asserts an **untrusted** vault runs the
  scheduler but executes nothing (the safety guarantee), and serve stays up.
- **Spec.** `job-scheduler` gains a requirement that the default served deployment
  runs the job runtime, execution gated by vault trust — the existing "scheduler
  runs only when a spoke is present" invariant is unchanged (still true).

## Non-goals

- **Flag-free local `a2kay serve`.** a2kit has no app-declared default for
  `internal_uds` (it is a serve-invocation flag only), so a bare local
  `a2kay serve` still needs `--internal-uds`. The clean fix — an a2kit affordance
  for an app to declare that its `serve_services` need the spoke auto-provisioned —
  is logged as a Track-3 a2kit follow-up. This change enables the **shipped image**
  and documents the flag for local use.
- **Filesystem watcher** (out-of-band-edit freshness) and **cron schedules** —
  the other track-2 remainders, deferred.
