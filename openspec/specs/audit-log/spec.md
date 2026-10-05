# audit-log Specification

## Purpose
Every router invocation is recorded to an append-only SQLite sidecar, one database per a2kay instance and never shared across instances. The log is not derived and has no rebuild: losing it loses logging, not data. Bodies are excluded by default and sensitive verbs redact their args further, so the log stays safe to keep; its read surface is CLI-only, off the agent-facing tool set.

## Requirements

### Requirement: Audit log persists as DuckDB sidecar per instance

The system SHALL maintain an append-only audit log in a SQLite file (WAL mode) at `$A2KIT_CONFIG_HOME/a2kay/<instance>/audit.sqlite`. One database per a2kay instance; never shared across instances. The database is not derived — it has no rebuild operation; its loss is logging loss, not data loss. A corrupt audit file is never set aside or rebuilt: the error is reported. Timestamps are stored in UTC and read back as UTC-aware datetimes, and a time filter compares them in time order.

#### Scenario: Two instances have separate audit logs

- **GIVEN** `kay-demo` and `kay-alt` instances both run
- **WHEN** Robin writes an entity to `kay-demo`
- **THEN** the entry appears in `kay-demo`'s audit.sqlite only, not `kay-alt`'s

#### Scenario: A time window filters in time order

- **GIVEN** entries at 09:00, 10:00 and 11:00 UTC
- **WHEN** the log is queried with `since` 09:30 and `until` 10:30 UTC
- **THEN** only the 10:00 entry is returned, with a UTC-aware `ts`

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

### Requirement: Audit log is append-only at application level

The system SHALL only ever INSERT into the audit table from application code. No application code path SHALL execute UPDATE or DELETE on audit rows. The database file remains writable by the operator at the filesystem level (tamper-resistance is not promised in v0.1).

#### Scenario: No application UPDATE path exists

- **WHEN** the codebase is searched for `UPDATE audit_log` or `DELETE FROM audit_log`
- **THEN** no production code path executes these statements

### Requirement: Read surface defaults to CLI-only

The system SHALL expose `admin.audit_log(filter?, limit?, cursor?)` with `surfaces=("cli",)` per a2kit verb metadata (a2kit 0.43 — the `visibility="cli"` kwarg no longer exists). The audit-read verb is reachable only via the CLI: it MUST NOT appear on the MCP agent surface, and MUST NOT appear on the HTTP API surface. This protects against accidental claude.ai exposure of audit trails and keeps the audit read path an operator-local concern. An operator MAY widen the surface explicitly by editing the verb's `surfaces=` tuple.

#### Scenario: MCP cannot read audit log by default

- **WHEN** a claude.ai client lists available MCP tools
- **THEN** `admin.audit_log` does NOT appear in the listing

#### Scenario: HTTP API does not expose the audit read

- **WHEN** the composed HTTP API surface is enumerated
- **THEN** `admin.audit_log` does NOT appear (it is CLI-only)

#### Scenario: CLI lists audit entries

- **WHEN** `a2kay admin audit-log --verb=entity.create --limit=10` is executed
- **THEN** the most recent 10 `entity.create` audit entries are returned as page-tsv

### Requirement: Audit entry includes schema_version

The system SHALL include a `schema_version` field on every audit entry. Version `1` was the v0.1 schema; version `2` adds `session_id` and changes `principal` from the MCP session id to the resolved principal. The schema MAY add fields in future versions but MUST NOT remove fields without a documented migration. Rows written under version `1` SHALL stay readable.

#### Scenario: Version field present

- **WHEN** any audit entry is written
- **THEN** the `schema_version` column equals 2

#### Scenario: Old rows stay readable

- **GIVEN** an audit database holding version `1` rows
- **WHEN** `a2kay admin audit-log` lists entries
- **THEN** the version `1` rows are returned with a null `session_id`

### Requirement: An existing DuckDB log is migrated once and kept

When an audit log or run history store opens and the previous store's DuckDB file (`audit.duckdb`, `runs.duckdb`) exists beside it, the system SHALL copy every row into the SQLite file in one transaction, SHALL check that the number of rows copied equals the number in the DuckDB file before committing, and SHALL then rename the DuckDB file (and its `.wal`) to `<name>.duckdb.migrated`. It SHALL NOT delete the DuckDB file. When the SQLite file already holds rows, equal counts SHALL be taken as a copy that finished before the rename (the rename is completed); unequal counts SHALL fail the open with an error naming both files and SHALL change neither. A DuckDB file that cannot be read SHALL fail the open with an error naming it. This migration SHALL be the only code that reads DuckDB.

#### Scenario: Rows move and the old file stays
- **GIVEN** an `audit.duckdb` holding three fictional entries and no `audit.sqlite`
- **WHEN** the audit store opens
- **THEN** `audit.sqlite` returns the three entries with the same verbs, principals, args, results and instants
- **AND** `audit.duckdb.migrated` exists and `audit.duckdb` does not

#### Scenario: A copy interrupted before the rename completes
- **GIVEN** an `audit.sqlite` already holding the same number of rows as `audit.duckdb`
- **WHEN** the audit store opens
- **THEN** no row is copied twice and `audit.duckdb` is renamed to `audit.duckdb.migrated`

#### Scenario: Diverged files refuse
- **GIVEN** an `audit.sqlite` holding a different number of rows than `audit.duckdb`
- **WHEN** the audit store opens
- **THEN** it fails with an error naming both files and neither file changes

#### Scenario: Only the migration imports DuckDB
- **WHEN** the import contracts are checked
- **THEN** no module but the legacy migration imports `duckdb`
