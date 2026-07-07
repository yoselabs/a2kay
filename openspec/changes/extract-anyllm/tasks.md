## 1. The anyllm package

- [x] 1.1 `packages/anyllm/` — pyproject (owns `httpx`), README, `src/anyllm/{base,anthropic_api,
  claude_code_cli}.py` (moved), new `errors.py` (`AnyLLMError`), `select.py` (`build_adapter`),
  `__init__.py`. Adapters raise `AnyLLMError`; no a2kay/a2kit import.
- [x] 1.2 `tests/test_adapters.py` (moved adapter/retry/safety tests, retargeted to `anyllm`) +
  `tests/test_no_a2kay_dependency.py` (AST guard).

## 2. a2kay seam

- [x] 2.1 `services/llm/select.py` — keep `registry.yml` reading; `build_adapter` via anyllm; wrap in
  `_A2kayLLMAdapter` translating `AnyLLMError`→`LLMError`; translate build failure → `NoProviderError`.
- [x] 2.2 `services/llm/__init__.py` — re-export `LLMAdapter` (from anyllm) + `select_provider`.
  `ctx.py` imports `LLMAdapter` from `anyllm`.
- [x] 2.3 a2kay `tests/services/llm/test_select_provider.py` — the 3 selection tests (default,
  unknown→NoProviderError, unavailable→NoProviderError), patching `anyllm.claude_code_cli.shutil.which`.

## 3. Workspace wiring

- [x] 3.1 root `pyproject.toml`: add `anyllm` dep + `{ workspace = true }` source + `testpaths` +
  `packages/*/tests/**` ruff ignore; Makefile typecheck includes `packages/anyllm/src`;
  `policies/data.json` upper-bound allowlist adds `anyllm`.

## 4. Verify

- [x] 4.1 `make check` green — moved adapter tests + a2kay translation tests are the guard.
- [x] 4.2 `openspec validate extract-anyllm --strict`.
- [x] 4.3 Strategy: mark `anyllm` graduated (packages/) in the design tree + graduation map.
