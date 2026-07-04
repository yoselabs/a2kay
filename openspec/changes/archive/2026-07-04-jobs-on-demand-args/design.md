# Design — jobs-on-demand-args

## Context

Jobs run as trusted subprocesses (`jobsdk.run_job_file` → `run(ctx)`), dispatched two ways: standalone `run_job` (DirectCtx, opens stores) and in-serve `JobSpawner.run` (LoopbackCtx over the spoke, under a minted lease). Coordinates reach the child via `_child_env` (`A2KAY_VAULT`, `A2KAY_SPOKE_UDS`, `A2KAY_SPOKE_TOKEN`, …). Result is a marker-prefixed JSON line on stdout. Timeout is enforced by `subprocess.run(timeout=...)`. The upcoming `binary-artifacts` change runs the untrusted-binary conversion as an in-serve job, so it needs to (a) hand the job the attachment to convert and (b) bound the parser's resources.

## Goals

- A job can receive a validated arguments dict without breaking existing `run(ctx)` jobs.
- Arguments never leak (no env, no process-listing exposure) and are size-bounded.
- The subprocess is bounded in memory, output size, and process count, not just time.
- No MCP surface change; standalone + loopback paths both carry args.

## Decisions

### D-1 — Arguments travel over the child's stdin as JSON

`execute_job_subprocess` writes the arguments as a single JSON object to the child's stdin (via `subprocess.run(input=...)`), and `jobsdk` reads stdin once at startup, before building `ctx`. Empty/absent stdin means no args (`None`).

Rejected: **environment variable** (`A2KAY_JOB_ARGS`) — env is visible in `/proc/<pid>/environ` and process listings, is inherited by any grandchild, and is size-limited; conversion args (and future job args) should not sit there. Rejected: **argv** — same visibility problem and shell-quoting hazards. stdin is private to the child, unbounded by env limits, and already unused by jobs.

Arguments MUST be a JSON object (`dict`); a non-object or a payload exceeding a size cap (`_MAX_ARGS_BYTES`, default 64 KiB) is refused with a typed error **before** the subprocess is spawned — the validation is a2kay's, not the job's.

### D-2 — `run(ctx, args)` is opt-in by signature; `run(ctx)` is unchanged

`jobsdk` inspects the job's `run` signature. If it accepts a second positional parameter, the harness calls `run(ctx, args)` (passing `{}` when no args were sent); otherwise it calls `run(ctx)` exactly as today. This keeps `intro_regen`/`profile_regen` (and any existing author's job) working untouched, and lets a new job opt into arguments simply by declaring the parameter.

Rejected: forcing every job to `run(ctx, args)` — a breaking convention change for zero benefit to argless jobs.

### D-3 — Resource limits via `preexec_fn` + `setrlimit`, per-job overridable

The spawn passes a `preexec_fn` that, in the forked child before `exec`, applies POSIX `setrlimit`:

- `RLIMIT_AS` — address space (memory) cap. Default generous enough for docling's CPU models (`_DEFAULT_MEM_BYTES`).
- `RLIMIT_FSIZE` — maximum bytes any single file the job writes may reach (a hostile parser cannot fill the disk).
- `RLIMIT_NPROC` — process count (a parser cannot fork-bomb).

Defaults live in a2kay; a job may tighten/loosen them via a `resource_limits` block in its metadata (validated against the same meta-schema path as other job meta). Limits compose with the existing wall-clock `timeout_seconds`. A job that trips a limit dies and is reported as a normal job failure (`status: failed`/killed), never corrupting the vault (writes funnel through the core, which either committed or did not).

Portability note: `RLIMIT_FSIZE` and `RLIMIT_NPROC` are reliably enforced on both Linux and macOS; `RLIMIT_AS` enforcement is strong on Linux (the deploy target) and best-effort on macOS (some allocators ignore it) — the offline container is the security boundary, and macOS is the dev host, so this is acceptable and documented. `preexec_fn` is POSIX-only, which matches a2kay's supported platforms.

### D-4 — On-demand dispatch threads args on both paths, no MCP change

`run_job(name, args=None)` and `JobSpawner.run(name, args=None, ...)` both accept and forward args; `admin.run_job(name, args=None)` exposes it CLI-only (`surfaces=_CLI`), unchanged in visibility. The agent never calls `run_job` — in `binary-artifacts`, the `upload` verb (server-side) dispatches the conversion job in-serve via the spawner. The frozen ten-tool MCP surface is not touched.

## Risks

- **`preexec_fn` + threads**: `preexec_fn` runs post-fork/pre-exec and must be async-signal-safe; `setrlimit` is. The serve process may be threaded, but the child calls only `setrlimit` then `exec`, so this is safe.
- **A too-tight default memory limit breaks docling**: mitigated by a generous `RLIMIT_AS` default sized for the baked CPU models, plus the per-job override so `binary-artifacts` can tune the conversion job specifically.
- **Args schema drift**: args are validated as a size-bounded JSON object here; per-job argument *shape* validation is the job's own concern (conversion validates its `path`/`role` in `binary-artifacts`).
