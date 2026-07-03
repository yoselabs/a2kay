## MODIFIED Requirements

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
