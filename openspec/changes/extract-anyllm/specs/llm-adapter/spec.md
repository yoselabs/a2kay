# llm-adapter Specification

## ADDED Requirements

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
