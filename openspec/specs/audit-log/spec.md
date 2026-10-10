# audit-log Specification

## Purpose
Every router invocation in the owner process is recorded as one line of an append-only JSON-lines file, rotated by size, one log per a2kay instance and never shared across instances. The log is not derived and has no rebuild: losing it loses logging, not data. Bodies are excluded by default and sensitive verbs redact their args further, so the log stays safe to keep; its read surface is CLI-only, off the agent-facing tool set.

## Requirements

### Requirement: Every router invocation emits one entry

The system SHALL, via `AuditMiddleware` wrapping the a2kit dispatcher, emit exactly one audit log entry per verb invocation (MCP or CLI) in the owner process. The entry MUST include: `ts` (UTC ISO 8601 with microseconds), `instance`, `principal`, `session_id`, `verb`, `args_redacted`, `result` (`ok` | `warn:<reason>` | `error:<reason>`), `latency_ms`, `trace_id` (uuid v4).

The trace id SHALL be minted and the principal resolved **before** the verb body runs, and both SHALL be published for the duration of the call so that the audit entry, the history commit trailers (`A2kay-Trace`, `A2kay-Principal`) and the change events of that call carry the same values. There SHALL be one principal resolver: `job:<name>` from the spoke lease when the call arrives over the spoke, `ui` when it arrives on an MCP session whose client names itself `a2kay-ui` (the web UI), `mcp:<client name>` on any other MCP session, and `cli` otherwise. Every call is recorded; none is sampled. `session_id` SHALL carry the MCP session id when there is one and be null otherwise. A verb invoked inside another audited call SHALL reuse the outer call's trace id and principal.

#### Scenario: Single entry per call

- **WHEN** `entity.read(type="project", id="P136")` is called once via CLI
- **THEN** exactly one line is appended to `audit.jsonl` with the call details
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

### Requirement: Bodies excluded by default

The system SHALL NOT include entity bodies or file contents in audit log entries by default. The `args_redacted` field MUST omit `body` and `frontmatter` payloads, retaining only ids, types, and slug-like identifiers.

#### Scenario: Update entity does not log body

- **WHEN** `entity.update(type="project", id="P136", body="<5000 chars of detail>")` is called
- **THEN** the audit entry's `args_redacted` field has no `body` key
- **AND** retains `type`, `id`, and metadata only

### Requirement: Sensitive verbs redact args further

The system SHALL redact arguments on verbs that carry sensitive payloads. `entity.create` and `entity.update` MUST NOT log inline attachment bytes: the `file` argument is dropped by the default redactor, and only `attachment_name`, `type`, and `attachment_role` are recorded. `admin.profile_set` MUST NOT log the full profile body (only that an update occurred).

#### Scenario: create args excludes attachment bytes

- **WHEN** `entity.create(type="artifact", parent="P136", file=<bytes>, attachment_name="estimate.xlsx", attachment_role="source")` is called
- **THEN** the audit entry's `args_redacted` includes `{type: "artifact", parent: "P136", attachment_name: "estimate.xlsx", attachment_role: "source"}`
- **AND** does NOT include the `file` bytes

### Requirement: Read surface defaults to CLI-only

The system SHALL expose `admin.audit_log(verb?, principal?, result_prefix?, since?, until?, limit?)` with `surfaces=("cli",)` per a2kit verb metadata (a2kit 0.43 — the `visibility="cli"` kwarg no longer exists). `since` and `until` are ISO 8601 instants (a naive value is UTC) and bound the entries returned; a value that does not parse is refused as an invalid argument. The read covers every retained file. The audit-read verb is reachable only via the CLI: it MUST NOT appear on the MCP agent surface, and MUST NOT appear on the HTTP API surface. This protects against accidental claude.ai exposure of audit trails and keeps the audit read path an operator-local concern. An operator MAY widen the surface explicitly by editing the verb's `surfaces=` tuple.

#### Scenario: MCP cannot read audit log by default

- **WHEN** a claude.ai client lists available MCP tools
- **THEN** `admin.audit_log` does NOT appear in the listing

#### Scenario: HTTP API does not expose the audit read

- **WHEN** the composed HTTP API surface is enumerated
- **THEN** `admin.audit_log` does NOT appear (it is CLI-only)

#### Scenario: CLI lists audit entries

- **WHEN** `a2kay admin audit-log --verb=entity.create --limit=10` is executed
- **THEN** the most recent 10 `entity.create` audit entries are returned as page-tsv

#### Scenario: CLI lists a time window

- **GIVEN** entries at 09:00, 10:00 and 11:00 UTC
- **WHEN** `a2kay admin audit-log --since=2026-07-01T09:30:00Z --until=2026-07-01T10:30:00Z` is executed
- **THEN** only the 10:00 entry is returned

### Requirement: The audit log is a rotated JSON-lines file per instance

The system SHALL keep the audit log as a JSON-lines file at
`$A2KAY_CONFIG_HOME/a2kay/<instance>/audit.jsonl`: one JSON object per line, one line per
recorded verb call, never shared across instances. The log is not derived — it has no rebuild;
its loss is logging loss, not data loss. Before an append that would take `audit.jsonl` past
5 MiB (5,242,880 bytes), the system SHALL rename `audit.jsonl.3` to `audit.jsonl.4` (replacing
it), `audit.jsonl.2` to `.3`, `audit.jsonl.1` to `.2`, `audit.jsonl` to `.1`, and start a new
`audit.jsonl`, so at most five files are kept. A line SHALL never be split across files. Each
append SHALL write the whole line and flush it; it SHALL NOT `fsync`. Timestamps are written as
UTC ISO 8601 and read back as UTC-aware datetimes, and a time filter compares them in time order.

#### Scenario: Two instances have separate audit logs

- **GIVEN** `kay-demo` and `kay-alt` instances both run
- **WHEN** Robin writes an entity to `kay-demo`
- **THEN** the entry appears in `kay-demo`'s `audit.jsonl` only, not `kay-alt`'s

#### Scenario: A time window filters in time order

- **GIVEN** entries at 09:00, 10:00 and 11:00 UTC
- **WHEN** the log is queried with `since` 09:30 and `until` 10:30 UTC
- **THEN** only the 10:00 entry is returned, with a UTC-aware `ts`

#### Scenario: A full file rotates

- **GIVEN** an `audit.jsonl` within one line of the size limit and `audit.jsonl.1` through `.4` present
- **WHEN** one more call is recorded
- **THEN** the previous `audit.jsonl` is `audit.jsonl.1`, the previous `.4` is gone, and the new `audit.jsonl` holds only the new line

#### Scenario: Reads span the retained files

- **GIVEN** entries written before and after a rotation
- **WHEN** the log is queried with no filter
- **THEN** entries from `audit.jsonl` and `audit.jsonl.1` are returned, newest first

### Requirement: A line that cannot be read is skipped

A reader of the audit log SHALL skip a line that does not parse as an audit entry — a line torn
by a crash mid-write, or one edited by hand — and SHALL return every other matching entry. A
retained file that is missing SHALL be skipped. A read SHALL NOT fail because of either.

#### Scenario: A torn last line

- **GIVEN** an `audit.jsonl` holding two entries and a third line cut off mid-object
- **WHEN** the log is queried
- **THEN** the two entries are returned and the query does not raise

### Requirement: Only the owner appends to the audit log

Only the process that holds the vault's owner lock SHALL append to the audit log. A CLI verb run
while a server owns the vault is a call to that server (serve-single-owner), so the server
appends its line, by principal `cli`.

#### Scenario: A read beside a server leaves no line

- **GIVEN** a server owns the vault
- **WHEN** `a2kay admin locate --ref project/7` runs from the CLI
- **THEN** it succeeds and `audit.jsonl` holds exactly one line for that call, appended by the
  server, by principal `cli`

### Requirement: Application code only appends to the audit log

The system SHALL only ever append lines to `audit.jsonl` from application code. No application code path SHALL rewrite or delete a line; the only removal is rotation dropping the oldest retained file. The files remain writable by the operator at the filesystem level (tamper-resistance is not promised).

#### Scenario: No application rewrite path exists

- **WHEN** the audit store's code is read
- **THEN** it opens `audit.jsonl` only in append mode and removes a file only by rotation

### Requirement: Every audit entry carries schema_version 2

The system SHALL include a `schema_version` field on every audit entry. Version `2` is the current record: it carries `session_id` and the resolved `principal`. The schema MAY add fields in future versions but MUST NOT remove fields without a documented migration.

#### Scenario: Version field present

- **WHEN** any audit entry is written
- **THEN** its `schema_version` equals 2

### Requirement: A bridged call is attributed to the client behind the bridge

On an MCP request carrying `X-A2kay-Client`, the principal resolver SHALL use that name in
`mcp:<client name>`; on one carrying `X-A2kay-Session`, `session_id` SHALL be that value. A history
commit made inside a call with a `session_id` SHALL carry the trailer `A2kay-Session: <session_id>`.

#### Scenario: A commit names its session

- **GIVEN** a call with principal `mcp:claude-code` and session `a1b2c3`
- **WHEN** it writes an entity
- **THEN** the commit carries `A2kay-Principal: mcp:claude-code` and `A2kay-Session: a1b2c3`
