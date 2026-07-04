# Tasks — jobs-on-demand-args

Tests-first (AGENTS.md §2). Whole-codebase `make check` green, no carve-outs (§1). Async verbs via `asyncio.run`, not pytest-asyncio. Throwaway vaults under `tmp_path`; never touch the real vault.

## 1. Args over stdin + `run(ctx, args)` (jobsdk)
- [x] 1.1 Write tests: a job declared `run(ctx, args)` receives a passed dict; a job declared `run(ctx)` is unaffected whether or not args are supplied; empty/absent stdin → args `{}`/None; args are read from stdin (not env).
- [x] 1.2 In `jobsdk.py`: read stdin once at startup, parse JSON (empty → no args); inspect `run`'s signature (`inspect.signature`) and call `run(ctx, args)` when it accepts a second positional param, else `run(ctx)`. Keep async-run rejection + result-marker output unchanged.

## 2. Runner threads + validates args, applies rlimits (runner.py)
- [x] 2.1 Write tests: `run_job(name, args)` passes args to the child over stdin; non-dict args or serialized size > `_MAX_ARGS_BYTES` raises a typed error and spawns NO subprocess; the standalone path still works with no args.
- [x] 2.2 In `services/jobs/runner.py`: add `args=None` to `run_job` and `execute_job_subprocess`; validate (JSON object, size cap) before spawn; pass `input=<json>` to `subprocess.run`. Add a `preexec_fn` applying `setrlimit(RLIMIT_AS|RLIMIT_FSIZE|RLIMIT_NPROC)` from defaults + the job's `resource_limits` meta override. Keep timeout handling.
- [x] 2.3 Write a test: a job with a small `resource_limits` file-size cap that writes a larger file fails cleanly and the process survives; a job can read its own `getrlimit` and see the configured caps.

## 3. Spawner threads args (spawner.py)
- [x] 3.1 Write test: `JobSpawner.run(name, args=...)` delivers args to the job over stdin; lease still minted-before / revoked-on-exit including on failure/timeout.
- [x] 3.2 In `services/jobs/spawner.py`: add `args=None` to `JobSpawner.run`, thread it into `execute_job_subprocess`. No change to lease minting/revocation.

## 4. Admin on-demand run with args (CLI-only)
- [x] 4.1 Write test: `admin.run_job(name, args=...)` runs the job with the args (DirectCtx standalone path); still `surfaces=_CLI` (absent from MCP).
- [x] 4.2 In `routers/admin.py`: add `args: dict | None = None` to `run_job`, thread to `run_job_svc`. Keep CLI-only.

## 5. Job metadata `resource_limits`
- [x] 5.1 Write test: a job declaring `resource_limits` in metadata is discovered without executing code (metadata-only read) and the override reaches the spawn.
- [x] 5.2 Add `resource_limits` to the job metadata model + its meta validation (mirror how `timeout_seconds`/`needs` are declared/validated). Document defaults.

## 6. Gate
- [x] 6.1 Confirm `intro_regen`/`profile_regen` (both `run(ctx)`) are unchanged and their e2e tests pass.
- [x] 6.2 Run `make check` — full green, no carve-outs. Run `openspec validate jobs-on-demand-args --strict`.
