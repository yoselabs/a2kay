## Why

a2kay already had the "stop caring which LLM" seam built in-repo: an `LLMAdapter` protocol with two
proven backends (`claude-code-cli` subscription path + `anthropic-api` per-token) behind a selector.
That is a real two-backend abstraction — the `anyllm` archetype from the micro-software strategy — and
the strategy verdicted it **build · reuse** (no library covers the `claude -p` subscription path + a
neutral interface). It has an obvious second consumer (any app that wants provider-neutral completion),
so per the graduation rule it earns a `packages/` home.

## What Changes

- **Add the `anyllm` package** (`packages/anyllm/`) — the `LLMAdapter` protocol, both adapters
  (`AnthropicApiAdapter`, `ClaudeCodeCliAdapter` with its `--bare`/key-scrub safety rules + retry),
  a generic `build_adapter(provider, config)` factory, and its own `AnyLLMError`. Zero a2kay/a2kit
  coupling (AST-guarded).
- **Shrink a2kay's `services/llm/` to a seam** — `select.py` keeps a2kay's `registry.yml` reading
  (config policy) and wraps the `anyllm` adapter in a translator that maps `AnyLLMError` → a2kay
  `NoProviderError` (selection) / `LLMError` (completion), preserving the error-dispatch contract.
  `ctx.llm` typing points at `anyllm.LLMAdapter`.
- **Pin the boundary** in `llm-adapter`: adapters live in the neutral package; a2kay translates at the
  seam.

## Capabilities

### Modified Capabilities
- `llm-adapter`: the adapters + factory move to the neutral `anyllm` package; a2kay consumes it via a
  registry-policy + error-translation seam.

## Impact

- **Code**: new `packages/anyllm/` (moved `base`/`anthropic_api`/`claude_code_cli` + new `errors`,
  `select`, `__init__`); a2kay `services/llm/` shrinks to `select.py` (registry + translator) +
  `__init__.py`. `ctx.py` imports `LLMAdapter` from `anyllm`. Behavior-preserving.
- **Tests**: adapter tests move to `packages/anyllm/tests/` (retargeted, `LLMError`→`AnyLLMError`) +
  a no-a2kay-import guard; a2kay keeps `test_select_provider.py` (registry + translation → typed
  errors).
- **Deps**: `anyllm` owns `httpx` for its API adapter (a2kay keeps `httpx` for `ctx.py`); workspace
  member + `pyproject_upper_bound` allowlist + `testpaths` + Makefile typecheck updated.
- **The translation seam is a reuse investment, not a simplification**: it adds a thin wrapper to a2kay
  so the package can stay host-agnostic — the honest cost of a reusable `packages/` member.
- **Out of scope**: adding new providers; changing selection/retry behavior; the `registry.yml` shape.
