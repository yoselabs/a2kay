# llm-adapter Specification

## Purpose
`ctx.llm` — the pluggable path from a job to a model, selected from machine-local config rather than baked into the job. Plain CRUD never requires LLM credentials, so a vault stays fully usable with no model configured at all. The claude-code-cli adapter enforces non-negotiable safety rules and the per-token API adapter retries transient failures; the adapters themselves are substrate and live in the neutral `anyllm` package.

## Requirements
### Requirement: ctx.llm is a pluggable adapter selected from machine-local config

A job declaring `needs: ["llm"]` SHALL receive a `ctx.llm` adapter exposing a
completion call parameterized by the job's `llm_model`. The active provider SHALL
be selected from machine-local `registry.yml` (per ADR 0014), not from the vault.
The default provider SHALL be `claude-code-cli`; `anthropic-api` SHALL also be
available in v0.1.

#### Scenario: a job gets the configured provider

- **WHEN** `registry.yml` selects a provider and a job needs `llm`
- **THEN** `ctx.llm` is backed by that provider
- **AND** completion uses the job's declared `llm_model`

#### Scenario: a job needing llm with no provider fails informatively

- **WHEN** a job declares `needs: ["llm"]` but no provider is configured
- **THEN** the run fails with a clear "no LLM provider configured" error
- **AND** no partial/garbage completion is returned

### Requirement: The claude-code-cli adapter enforces non-negotiable safety rules

The `claude-code-cli` adapter SHALL: scrub `ANTHROPIC_API_KEY` from the child
process environment; NEVER pass `--bare`; request and parse only
`--output-format json`; and fail loudly on auth or credit exhaustion — it MUST
NOT silently fall back to per-token API billing. The adapter SHALL probe for the
CLI and warn when it is absent.

#### Scenario: ANTHROPIC_API_KEY is scrubbed from the child env

- **WHEN** the claude-code-cli adapter invokes `claude -p`
- **THEN** `ANTHROPIC_API_KEY` is absent from the subprocess environment

#### Scenario: --bare is never passed

- **WHEN** the adapter builds its CLI argument list
- **THEN** `--bare` is not present
- **AND** `--output-format json` is present

#### Scenario: auth/credit failure is surfaced, not masked

- **WHEN** `claude -p` exits non-zero on auth/credit exhaustion
- **THEN** the adapter raises a loud failure
- **AND** does not retry against the billed API

#### Scenario: missing CLI is detected

- **WHEN** the claude CLI is not installed and the adapter is probed
- **THEN** the runtime warns that the provider is unavailable

### Requirement: Plain CRUD never requires LLM credentials

a2kay's interactive verbs and jobs that do not declare `needs: ["llm"]` SHALL
function with no LLM provider configured. Only LLM-declaring jobs require a
provider.

#### Scenario: CRUD works without any provider

- **WHEN** no LLM provider is configured
- **THEN** entity/graph/ontology verbs and non-LLM jobs still work

### Requirement: The per-token API adapter retries transient failures

The `anthropic-api` adapter SHALL retry transient failures — network errors and retryable HTTP
statuses (429 and 5xx) — with bounded exponential backoff, honoring a `Retry-After` header when
present, and SHALL raise only after the retry budget is exhausted. Non-retryable failures (missing
credentials, 4xx other than 429, a malformed response) SHALL NOT be retried.

#### Scenario: a transient failure is retried and then succeeds

- **WHEN** the first request raises a network error or returns a 503 and a subsequent attempt returns 200
- **THEN** `complete` returns the successful response's text without surfacing the transient failure

#### Scenario: a non-retryable failure is not retried

- **WHEN** the API returns 401 (bad credentials)
- **THEN** `complete` raises immediately without a second attempt

#### Scenario: an exhausted retry budget raises

- **WHEN** every attempt within the budget returns a retryable failure
- **THEN** `complete` raises `LLMError` marked retryable after the last attempt

### Requirement: LLM adapters live in the substrate-neutral anyllm package

The LLM adapter protocol and its backends (`claude-code-cli`, `anthropic-api`) SHALL live in the
`anyllm` package, which SHALL NOT depend on a2kay, a2kit, or a2effect. a2kay SHALL consume `anyllm`
through a thin seam that reads its machine-local `registry.yml` (config policy) and translates
`anyllm`'s `AnyLLMError` into a2kay's typed errors (`NoProviderError` at selection, `LLMError` at
completion), so the error dispatcher and `ctx.llm` callers keep seeing a2kay's typed errors.

#### Scenario: the package carries no host coupling

- **WHEN** the `anyllm` package source is inspected
- **THEN** it imports no `a2kay`, `a2kit`, or `a2effect` module
- **AND** its adapters raise `anyllm.AnyLLMError`, not a host error type

#### Scenario: a2kay translates provider errors at the seam

- **WHEN** a configured provider is unknown or unusable
- **THEN** `select_provider` raises a2kay's `NoProviderError`
- **AND** an `AnyLLMError` raised during `complete` surfaces to a2kay callers as an `LLMError`

