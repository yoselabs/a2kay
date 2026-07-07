# llm-adapter Specification

## ADDED Requirements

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
