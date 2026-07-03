## 1. LoopbackCtx (tests first)

- [x] 1.1 Write `tests/services/jobs/test_loopback_ctx.py`: a `LoopbackCtx` backed by a fake/real spoke client maps `ctx.read/create/update/delete/move` → `entity_*` and `ctx.graph.*` → `graph_*` canonical verbs; returns are re-hydrated to the same model shape as `DirectCtx` (assert `ctx.read(...).frontmatter["title"]` and attribute access both work); `ctx.llm` resolves locally and is unaffected.
- [x] 1.2 Add `LoopbackCtx` to `src/a2kay/services/jobs/ctx.py` (alongside the existing `JobContext`): constructed with a `SpokeClient`; synchronous `invoke` calls; a verb→response-model map (`entity_read→EntityRead`, `entity_create→CreateResult`, …) re-hydrating results, raw dict for unmapped; `graph` facade routing `graph_*` verbs; `llm` passthrough. Same method names/signatures as `DirectCtx`.

## 2. jobsdk dual-mode dispatch (tests first)

- [x] 2.1 Write `tests/test_jobsdk_dispatch.py`: with `A2KAY_SPOKE_UDS`/`A2KAY_SPOKE_TOKEN` set, `run_job_file` builds `LoopbackCtx` and does NOT call `build_components` (assert via monkeypatch/spy that the stores are never opened); with them absent, it builds `DirectCtx` in-process as before.
- [x] 2.2 Update `src/a2kay/jobsdk.py::run_job_file`: branch on the spoke env vars. Loopback branch builds a `VaultLayout` (env-derived, cheap, no store open), resolves `ctx.llm` locally when `needs:["llm"]`, opens `a2kit.spoke.client(uds, token)`, builds `LoopbackCtx`. Direct branch unchanged.

## 3. In-serve JobSpawner (tests first)

- [x] 3.1 Write `tests/services/jobs/test_spawner.py`: a `JobSpawner` mints a lease, spawns the job with the spoke env, and revokes the lease on exit — asserted for success, failure, AND timeout (no live token remains after any outcome). Trust-gating still refuses untrusted vaults before spawning.
- [x] 3.2 Add `src/a2kay/services/jobs/spawner.py::JobSpawner(layout, leases)` with `run(name, *, spoke_uds) -> JobRunResult`: trust-check + `_find` (reuse `runner` helpers), `mint`, spawn `python -m a2kay.jobsdk <job>` with `A2KAY_SPOKE_UDS`/`A2KAY_SPOKE_TOKEN` added to the child env, enforce `timeout_seconds`, parse the result line, and `revoke` in `finally`. Reuse `runner._child_env` / `_parse_result_line` / `JobRunResult` (extract shared helpers if needed; no duplication).

## 4. First real job (e2e proof)

- [x] 4.1 Write `tests/test_job_loopback_e2e.py`: stand up the a2kay app + spoke over a tmp `0600` UDS (mirror `tests/test_spoke.py`) with the runtime HELD (DuckDB open in the parent), trust the tmp vault, drop a real job into the vault's jobs dir, run it through `JobSpawner.run(name, spoke_uds=...)`, and assert: the job's `ctx` write landed in the core's store (visible via a parent read), the subprocess never opened its own DuckDB, and the lease was revoked after.
- [x] 4.2 Add the first bundled/sample job (e.g. a minimal "profile-touch": read an entity via `ctx`, update a field via `ctx`) used by the e2e test, with valid `__a2kay_job__` metadata.

## 5. Verification

- [x] 5.1 Whole-codebase `make check` green (ruff check + ruff format + ty + a2lint + pytest), per AGENTS.md §1 — no carve-outs.
- [x] 5.2 `openspec validate a2kay-job-loopback --strict` clean.
