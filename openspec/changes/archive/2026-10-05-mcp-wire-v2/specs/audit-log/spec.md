## MODIFIED Requirements

### Requirement: Every router invocation emits one entry

The system SHALL, via `AuditMiddleware` wrapping the a2kit dispatcher, emit exactly one audit log entry per verb invocation (MCP or CLI). The entry MUST include: `ts` (UTC ISO 8601 with ms), `instance`, `principal`, `session_id`, `verb`, `args_redacted`, `result` (`ok` | `warn:<reason>` | `error:<reason>`), `latency_ms`, `trace_id` (uuid v4).

The trace id SHALL be minted and the principal resolved **before** the verb body runs, and both SHALL be published for the duration of the call so that the audit entry, the history commit trailers (`A2kay-Trace`, `A2kay-Principal`) and the change events of that call carry the same values. There SHALL be one principal resolver: `job:<name>` from the spoke lease when the call arrives over the spoke, `ui` when it arrives on an MCP session whose client names itself `a2kay-ui` (the web UI), `mcp:<client name>` on any other MCP session, and `cli` otherwise. Every call is recorded; none is sampled. `session_id` SHALL carry the MCP session id when there is one and be null otherwise. A verb invoked inside another audited call SHALL reuse the outer call's trace id and principal.

#### Scenario: Single entry per call

- **WHEN** `entity.read(type="project", id="P136")` is called once via CLI
- **THEN** exactly one row is appended to audit.duckdb with the call details
- **AND** its principal is `cli`

#### Scenario: Failed call still logs

- **WHEN** `entity.read(type="project", id="nonexistent")` fails with `not_found`
- **THEN** an audit entry is written with `result="error:not_found"`

#### Scenario: The audit row and the commit share a trace id

- **WHEN** an MCP client named `claude-code` calls `update` on person "Robin Vale"
- **THEN** the audit row's `trace_id` equals the commit's `A2kay-Trace` trailer
- **AND** the row's principal is `mcp:claude-code` and equals the commit's `A2kay-Principal`

#### Scenario: A job's call is attributed to the job

- **WHEN** job `adopt_inbox` calls `create` over the spoke
- **THEN** the audit row's principal is `job:adopt_inbox`

#### Scenario: The trace id is visible inside the verb

- **WHEN** a verb body reads the current trace id
- **THEN** it gets the value the audit row will carry, not an empty value

#### Scenario: A call from the web UI is attributed to the UI

- **WHEN** an MCP client named `a2kay-ui` calls `read`
- **THEN** the audit row's principal is `ui`

