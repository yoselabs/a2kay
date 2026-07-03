## Context

Foundation + discovery are archived. ADR 0018 (jobs: PEP 723 + `uv run --script`
subprocess + per-vault trust) and ADR 0019 (LLM: pluggable `ctx.llm`, default
claude-code-cli) are Accepted. R143 validated the single-user threat model:
hard sandboxing is multi-tenant overkill; the trust posture mirrors direnv /
VSCode-trust / Claude-Code. The only v0.1 consumer (profile/intro regen) is a
later change, so this ships the substrate alone.

**Loopback decision (settled with Robin): harness + in-process for v0.1.** The
trusted subprocess imports a2kay, builds the app, and hands the job a `ctx`
wired directly to the real routers + LLM adapter. MCP-client (`fastmcp.Client`)
loopback and language-agnostic jobs are deferred to v0.2.

**Execution-substrate revision (settled with Robin — REVISES ADR 0018).** ADR
0018 specified `uv run --script` with isolated PEP 723 deps. That is
incompatible with the harness-in-process choice: a2kay cannot be imported into
an isolated uv-script env — its `[tool.uv] override-dependencies` typer fix does
not propagate into an ephemeral `uv run --with`/`--script` resolution (verified:
`uv run --with-editable a2kay --script job.py` → docling/typer unsatisfiable),
and a2kay drags docling/torch (multi-GB) that a regen job has no use for.
Decision: v0.1 runs jobs as a subprocess **under a2kay's own interpreter**
(`sys.executable -m a2kay.jobsdk <job>`), inheriting a2kay's resolved env.
Consequences: **no per-job dependency isolation** (jobs use a2kay's env +
stdlib), and **`uv` is not a runtime dependency**. Per-job deps / language-
agnostic jobs return in v0.2 via the MCP-client loopback path. An ADR amendment
records this.

## Goals / Non-Goals

**Goals:**
- Run a user-authored job from `.a2kay/jobs/` that calls a2kay's validated
  surface and (optionally) an LLM, inert until trusted, with a timeout.
- Trust that lives outside the vault, invalidates on edit, explicit on CI.
- An LLM adapter that uses the Max subscription by default and never silently
  bills the per-token API.

**Non-Goals:**
- A concrete regen job (separate later change).
- In-process scheduler daemon, hooks, OS sandboxing (all v0.2+).
- MCP-client loopback / non-Python jobs (v0.2).
- Multi-provider beyond claude-code-cli + anthropic-api (v0.2 roadmap in ADR 0019).

## Decisions

- **Execution = subprocess under a2kay's interpreter, logic = in-process harness.**
  The runner spawns `[sys.executable, "-m", "a2kay.jobsdk", <job>, ...]` with
  `A2KAY_INSTANCE`/`A2KAY_VAULT`/provider passed via env. The subprocess gives a
  timeout/kill boundary and the "inert until trusted" property (the runner checks
  trust *before* spawning); it inherits a2kay's resolved env so `import a2kay`
  works with the typer override intact. `a2kay.jobsdk.__main__` loads the job
  module, builds the app via the harness, calls `run(ctx)`, and prints a single
  JSON result line on stdout that the runner captures. (No `uv`, no PEP 723
  resolution — see the substrate revision above.)

- **`ctx` is a thin facade over the built app's routers.** `ctx.read/exists/list/
  create/update/delete/move` delegate to the in-process `EntityRouter` (so
  validation + activity logging are identical to interactive calls); `ctx.graph.*`
  to `GraphRouter`; `ctx.llm` to the selected adapter. The facade keeps jobs off
  a2kay's internal APIs (router method names only), easing the v0.2 swap to an
  MCP-client-backed `ctx` with the same surface.

- **Single DB holder in the common case.** v0.1 `run_job` is a CLI-only admin
  verb, typically invoked when no long-running server holds `graph.duckdb`, so
  the subprocess is the sole holder. The server-mode case (a long-running MCP
  server + concurrent job) is a documented v0.2 concern; vault-file races are
  already covered by optimistic concurrency (`if_version`), and the derived graph
  is reconstructable via `reindex`.

- **Discovery is AST-only.** `list_jobs` parses each `.a2kay/jobs/*.py` with the
  `ast` module to read the `__a2kay_job__` literal — never imports. This is the
  reviewability guarantee: an operator inspects jobs (and the metadata listing)
  before trusting. Non-literal metadata → the job is reported invalid.

- **Trust = content hash, recorded machine-local.** A grant keys `(vault_path)`
  → SHA-256 over the canonicalized concatenation of all `.a2kay/jobs/*.py`,
  stored in `$A2KIT_CONFIG_HOME/a2kay/trust.yml` (reusing the SHA-256 +
  canonicalization from `core/version.py`). Any job edit/add changes the hash →
  grant no longer matches → `run_job` refused until re-trust. Never written into
  the vault.

- **LLM adapters behind a Protocol.** `LLMAdapter.complete(prompt, *, model) -> str`.
  `ClaudeCodeCliAdapter`: subprocess `claude -p --output-format json --model M`,
  child env = parent env minus `ANTHROPIC_API_KEY`, never `--bare`, parse the
  JSON envelope, raise loudly on non-zero/auth/credit. `AnthropicApiAdapter`:
  `httpx` to the Messages API with a key from `registry.yml`/env. Provider chosen
  from `registry.yml` `providers:` (machine-local). `needs:["llm"]` with no
  provider → informative failure; missing CLI → probe-warn.

- **Verbs on AdminRouter (CLI-only), logic in services.** Per ADR 0018 the verbs
  are `admin.{list_jobs,run_job,job_status,trust_vault,untrust_vault}`. They stay
  thin (`expose=("cli",)`, `@audited`) and delegate to `services/jobs/` +
  `services/llm/` so `admin.py` keeps its A2K014 SLOC budget and the router count
  stays at 5 (no 6th router).

## Risks / Trade-offs

- **[No per-job dependency isolation — a job can import anything in a2kay's env]**
  → accepted for v0.1 (the only consumer is a2kay's own regen); the trust gate +
  AST review remain the real control over what a job does. Per-job deps return in
  v0.2 with the MCP-loopback path. The `__a2kay_job__.requires` note documents
  intent but is not enforced.
- **[Importing a2kay in the job subprocess re-runs first-light indexing per run]**
  → acceptable for scheduled regen; if it becomes hot, cache/skip first-light
  when the graph db is fresh (already idempotent). Noted, not optimized in v0.1.
- **[`claude -p` JSON envelope shape may drift]** → parse defensively, fail loud
  on unexpected shape rather than returning empty; pin the parsing to documented
  fields only.
- **[No OS sandbox: a trusted-but-buggy job can touch the whole vault]** → that is
  the accepted single-user threat model (R143); the timeout + subprocess kill are
  the only v0.1 containment. Default-deny egress + OS confinement is the named
  v0.2 hardening.
- **[Trust hash over all jobs means editing one job re-prompts for all]** →
  intentional (direnv parity, simplest correct); per-job granularity is a v0.2
  refinement if it chafes.

## Open Questions

- ADR amendment: record the execution-substrate revision (drop `uv run --script`
  / PEP 723 isolation for v0.1; jobs run under `sys.executable` in a2kay's env;
  per-job deps + language-agnostic jobs deferred to a v0.2 MCP-loopback path) as
  a superseding note on ADR 0018. Do this when the change lands.
- `job_status` persistence: in-memory last-run (process-local) is enough for the
  CLI-invocation model in v0.1; a durable run-history table is deferred unless the
  v0.2 scheduler needs it.
