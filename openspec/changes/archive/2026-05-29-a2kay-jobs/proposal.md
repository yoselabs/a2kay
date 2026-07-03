## Why

a2kay's higher-value capabilities — profile/intro distillation, weekly
summaries, broken-ref sweeps — are scheduled background work, not interactive
verbs. They need an execution substrate: a way to run user-authored code that
ships inside the portable vault, calls a2kay's validated surface and an LLM, and
stays inert until the user trusts it. ADR 0018 (jobs) and ADR 0019 (LLM adapter)
lock the shape; this change builds the substrate so regen and friends can land
on top of it. The substrate ships first because its only v0.1 consumer (profile
regen) is itself a later change.

## What Changes

- **Jobs** live as single-file scripts in `.a2kay/jobs/<name>.py`, each with a
  `__a2kay_job__` metadata dict (`name`, `schedule`, `triggers`, `needs`,
  `llm_model`, `timeout_seconds`, `writes`) and a `run(ctx)` entrypoint.
- **Runner** spawns the job as a **subprocess in a2kay's own environment**
  (`sys.executable -m a2kay.jobsdk <job>`), so the job's `run(ctx)` gets `ctx`
  from an **in-process harness**: `ctx.read/write/...` wired to the real routers
  and `ctx.llm` to the configured adapter. **REVISES ADR 0018**: the original
  `uv run --script` + isolated PEP 723 deps is dropped for v0.1 — a2kay cannot be
  imported into an isolated uv-script env (its `[tool.uv]` typer override does not
  propagate, and it drags docling/torch). The consequence: **no per-job dependency
  isolation** (jobs use a2kay's env + stdlib) and **`uv` is not a runtime dep**.
  MCP-client loopback / language-agnostic jobs / per-job deps are v0.2.
- **Trust gate**: per-vault-per-machine, content-hashed, recorded **outside** the
  vault under `$A2KIT_CONFIG_HOME` (never in `.a2kay/`). Jobs are inert until
  trusted; editing a job invalidates trust. Prompt-on-first-interactive; explicit
  `a2kay admin trust_vault` on CI/non-interactive.
- **LLM adapter** `ctx.llm`: pluggable, default `claude-code-cli` (subscription
  `claude -p`), plus `anthropic-api`. Provider config in machine-local
  `registry.yml`. **BREAKING for jobs only**: the claude-code-cli adapter MUST
  scrub `ANTHROPIC_API_KEY` from the child env, never pass `--bare`, parse only
  `--output-format json`, and fail loudly on auth/credit exhaustion (never
  silently bill the API). Probe + warn on missing CLI.
- **Verbs** (admin namespace, CLI-only per ADR 0010): `list_jobs`, `run_job`,
  `job_status`, `trust_vault`, `untrust_vault`. `list_jobs` reads metadata by
  **AST parse** (never executes untrusted code).
- **Triggers v0.1**: manual (`run_job`) + external cron only. In-process
  scheduler daemon and hooks are v0.2. Hard sandboxing is deferred.
- The `__a2kay_job__` dict MAY carry a `requires` note for documentation, but
  v0.1 honors no per-job deps — jobs may import only a2kay's env + stdlib.

## Capabilities

### New Capabilities
- `job-runtime`: job-file shape + `__a2kay_job__` metadata, AST-based discovery,
  the `uv run --script` subprocess runner, the in-process `ctx` harness
  (read/write/llm), timeout + JSON-result capture, and `job_status`.
- `vault-trust`: content-hash trust recorded outside the vault, inert-until-trusted
  enforcement, trust invalidation on edit, and `trust_vault`/`untrust_vault`.
- `llm-adapter`: the pluggable `ctx.llm` interface, the claude-code-cli adapter
  (with its non-negotiable safety rules) and anthropic-api adapter, provider
  selection from `registry.yml`, and `needs:["llm"]` resolution.

### Modified Capabilities
<!-- None. Jobs are additive: new admin verbs + new services. No existing
     baselined capability's requirements change. -->

## Impact

- **New code**: `src/a2kay/services/jobs/` (manifest, runner, harness/ctx,
  trust), `src/a2kay/services/llm/` (adapter protocol + claude-code-cli +
  anthropic-api), `src/a2kay/jobsdk.py` (the `run(ctx)` entrypoint helper a job
  imports), job response models in `routers/responses.py`, 5 thin admin verbs in
  `routers/admin.py` delegating to the services.
- **Dependencies**: no new deps. Jobs run under the current interpreter
  (`sys.executable`) in a2kay's resolved env; `uv` is NOT required at runtime.
  The anthropic-api adapter uses the existing `httpx`.
- **Config**: `registry.yml` (machine-local, already defined by VaultLayout)
  gains a `providers` section; a new machine-local `trust.yml` (or registry key)
  records per-vault trust hashes.
- **Surfaces**: all job verbs are CLI-only (operator kit), not on MCP/API.
- **Security**: untrusted jobs never execute; LLM secrets are scrubbed; jobs run
  in a subprocess with a timeout. OS-level sandboxing is a documented v0.2 gap.
