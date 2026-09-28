## MODIFIED Requirements

### Requirement: MetaRouter exposes a `feedback` write verb on the MCP surface

The system SHALL expose a `meta.feedback` write verb on `MetaRouter`, agent-facing as the MCP
tool `feedback` (CLI `a2kay meta feedback`). It SHALL accept `situation` (string, required),
`friction` (string, required), `suggestion` (string, optional), and `kind` (string, default
`ux`), and SHALL persist one feedback record. The verb SHALL be `@audited("meta.feedback")` and
SHALL run inside the single write scope like every other vault write. Its description SHALL tell
an agent to call it when a tool or response was unhandy, confusing, or missing. The result SHALL
be `{id, kind, ts, source_tool}`, where `id` identifies the record; it SHALL carry no path.

#### Scenario: agent reports friction

- **WHEN** an agent calls `feedback(situation="linking two notes", friction="the tool wanted a full address, not a name", suggestion="accept a title")`
- **THEN** one feedback record is persisted
- **AND** the call is recorded once in the audit log as `verb="meta.feedback"`
- **AND** the result carries the record's `id` and no path

#### Scenario: feedback is on the agent MCP surface

- **WHEN** the MCP tools are listed
- **THEN** `feedback` is present

#### Scenario: minimal call omits optional fields

- **WHEN** `feedback(situation="…", friction="…")` is called with no `suggestion` and no `kind`
- **THEN** the record is persisted with `kind="ux"` and no suggestion
- **AND** the call does not raise
