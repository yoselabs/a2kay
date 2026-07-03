## 1. Job manifest + AST discovery

- [x] 1.1 `src/a2kay/services/jobs/manifest.py`: `JobMeta` dataclass (name, schedule, triggers, needs, llm_model, timeout_seconds, writes, requires); `discover(jobs_dir)` enumerates `.a2kay/jobs/*.py`
- [x] 1.2 Extract `__a2kay_job__` by AST parse only (no import/exec); non-literal or missing metadata → invalid with reason
- [x] 1.3 Detect missing `run` entrypoint via AST; mark invalid but keep other jobs listable

## 2. Trust gate

- [x] 2.1 `src/a2kay/services/jobs/trust.py`: content hash over canonicalized concat of `.a2kay/jobs/*.py` (reuse SHA-256 + canonicalization from `core/version.py`)
- [x] 2.2 Trust store at `$A2KIT_CONFIG_HOME/a2kay/trust.yml` keyed by vault path → hash; `grant`/`revoke`/`is_trusted` (never writes into the vault)
- [x] 2.3 `is_trusted` returns False when the recorded hash no longer matches (edited/added job invalidates trust)
- [x] 2.4 Add `trust_path` (or registry key) to `VaultLayout` for the machine-local trust file

## 3. LLM adapter

- [x] 3.1 `src/a2kay/services/llm/base.py`: `LLMAdapter` Protocol — `complete(prompt, *, model) -> str`; `LLMError`
- [x] 3.2 `ClaudeCodeCliAdapter`: subprocess `claude -p --output-format json --model M`; child env scrubbed of `ANTHROPIC_API_KEY`; never `--bare`; parse JSON envelope; fail loud on non-zero/auth/credit; CLI probe
- [x] 3.3 `AnthropicApiAdapter`: `httpx` to the Messages API; key from `registry.yml`/env
- [x] 3.4 `select_provider(registry)`: read `registry.yml` `providers:`; default `claude-code-cli`; informative error when a needed provider is absent

## 4. Harness + ctx + jobsdk

- [x] 4.1 `src/a2kay/services/jobs/ctx.py`: `JobContext` facade over a built app — `read/exists/list/create/update/delete/move` → EntityRouter; `graph.*` → GraphRouter; `llm` → adapter (only when `needs` includes `llm`)
- [x] 4.2 `src/a2kay/jobsdk.py` + `__main__`: read `A2KAY_INSTANCE`/`A2KAY_VAULT`/provider env, `build_app`, load the job module, build `ctx`, call `run(ctx)`, print one JSON result line; non-zero exit + JSON error on raise
- [x] 4.3 Ensure `ctx` writes go through the normal validation + activity/audit path (no bypass)

## 5. Runner

- [x] 5.1 `src/a2kay/services/jobs/runner.py`: `run_job(layout, name)` — check trust (refuse if untrusted, no exec), resolve job, spawn `[sys.executable, "-m", "a2kay.jobsdk", <job>, ...]` with env
- [x] 5.2 Enforce `timeout_seconds` (kill subprocess on overrun → timed-out result); capture stdout JSON → structured result
- [x] 5.3 `JobRunResult` (status: success/failed/timed-out, duration, result/error); process-local last-run store for `job_status`

## 6. Admin verbs (CLI-only)

- [x] 6.1 Add `list_jobs`, `run_job`, `job_status`, `trust_vault`, `untrust_vault` to `AdminRouter` (`expose=("cli",)`, `@audited`), delegating to the services; keep `admin.py` thin (A2K014)
- [x] 6.2 Job response models in `routers/responses.py` (JobSummary, JobRunResult, TrustResult, JobStatusResult)
- [x] 6.3 Map trust/llm/timeout failures to typed errors with the right a2effect `kind` (policy/infra/input)

## 7. Tests

- [x] 7.1 `tests/services/jobs/test_manifest.py`: AST discovery reads metadata without executing (side-effecting top-level code does NOT run); invalid jobs reported
- [x] 7.2 `tests/services/jobs/test_trust.py`: grant/revoke/is_trusted; recorded outside the vault; edit invalidates; untrusted `run_job` refused with no exec
- [x] 7.3 `tests/services/llm/test_adapters.py`: claude-code-cli builds argv with `--output-format json`, never `--bare`, scrubs `ANTHROPIC_API_KEY` (assert on a faked subprocess); fail-loud on non-zero; missing-provider error
- [x] 7.4 `tests/services/jobs/test_runner.py`: a trusted fixture job runs end-to-end, `ctx.write` creates a validated entity + activity row; timeout kills + reports timed-out; raising job → failed result, vault uncorrupted
- [x] 7.5 `tests/routers/test_admin_jobs.py`: the 5 verbs are CLI-only (not on MCP/API); list/run/status happy paths
- [x] 7.6 Non-LLM job + plain CRUD work with no provider configured

## 8. Quality gates

- [x] 8.1 `make a2lint` (static + rego + runtime), `ruff`, `ty` all green
- [x] 8.2 Full suite green (`uv run pytest -q`); `openspec validate a2kay-jobs --strict` clean
- [x] 8.3 Add the ADR-0018 superseding note (execution-substrate revision) in `Projects/136-a2kay/decisions/`; update `project_136_a2kay` memory
