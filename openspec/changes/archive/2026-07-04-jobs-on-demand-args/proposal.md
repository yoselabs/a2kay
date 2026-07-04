# Jobs on demand with arguments

## Why

The job substrate already gives a2kay exactly the isolation a security-sensitive workload needs: a trusted job runs in a **separate subprocess** (`python -m a2kay.jobsdk <job>`), under a **least-privilege lease** that is revoked on exit, **timeout-enforced**, routing all vault access back through the single-writer core over the internal spoke. What it lacks are the two things needed to run untrusted-input work (the incoming `binary-artifacts` conversion sandbox) on demand:

1. **Arguments.** A job's `run(ctx)` takes no input, so a job cannot be told *what* to act on. Conversion-as-a-job needs to be handed the attachment to convert.
2. **Resource limits.** The subprocess is bounded in *time* but not in *memory, output size, or process count*. A hostile document that drives a parser to exhaust memory or write an enormous file is currently only stopped by the wall-clock timeout.

This change adds job arguments and resource limits so the existing substrate becomes a real on-demand sandbox. It is the enabling primitive for `binary-artifacts`; it also hardens every existing job.

## What Changes

- **Jobs accept arguments.** A job may declare `run(ctx, args)`; the harness passes a validated arguments dict. Existing `run(ctx)` jobs are unaffected — the harness inspects the signature and only passes `args` when the job accepts it.
- **Arguments travel over the child's stdin as JSON**, not the environment. Env vars leak into process listings and child inheritance and are size-bounded; stdin is private to the child and read once before `ctx` is built. Arguments MUST be a JSON object and are size-capped; an oversized or non-object payload is refused before the subprocess is spawned.
- **On-demand dispatch carries arguments.** `run_job(name, args?)` (standalone), `JobSpawner.run(name, args?, ...)` (in-serve, the path the upcoming `upload` verb uses to dispatch conversion), and the CLI-only `admin.run_job(name, args?)` all thread the arguments through. No MCP surface change — `run_job` stays CLI/internal; the frozen ten-tool surface is untouched.
- **The job subprocess runs under resource limits.** Alongside the existing timeout, the spawn applies `setrlimit` caps for address space (memory), file size, and process count via a `preexec_fn`, with sensible defaults and a per-job `resource_limits` override in job metadata. A job that exceeds a limit fails cleanly (reported like any other job failure), never taking down the server.

## Impact

- Affected specs: `job-runtime` (runner + spawner carry args; resource limits on the subprocess; `run(ctx, args)` convention).
- Affected code: `services/jobs/runner.py` (`run_job(name, args)`, `execute_job_subprocess` writes args to child stdin + applies `preexec_fn` rlimits), `services/jobs/spawner.py` (`JobSpawner.run(name, args, ...)`), `jobsdk.py` (read args from stdin, signature-inspect `run`, call `run(ctx, args)`), `routers/admin.py` (`run_job(name, args?)`, CLI-only), job metadata (`resource_limits`).
- Backwards compatible: existing bootstrap jobs (`intro_regen`, `profile_regen`) keep `run(ctx)` and are unchanged; standalone and loopback dispatch paths keep working. Depends on nothing; unblocks `binary-artifacts`.
