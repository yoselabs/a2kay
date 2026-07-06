## MODIFIED Requirements

### Requirement: Sensitive verbs redact args further

The system SHALL redact arguments on verbs that carry sensitive payloads. `entity.create` and `entity.update` MUST NOT log inline attachment bytes: the `file` argument is dropped by the default redactor, and only `attachment_name`, `type`, and `attachment_role` are recorded. `admin.profile_set` MUST NOT log the full profile body (only that an update occurred).

#### Scenario: create args excludes attachment bytes

- **WHEN** `entity.create(type="artifact", parent="P136", file=<bytes>, attachment_name="estimate.xlsx", attachment_role="source")` is called
- **THEN** the audit entry's `args_redacted` includes `{type: "artifact", parent: "P136", attachment_name: "estimate.xlsx", attachment_role: "source"}`
- **AND** does NOT include the `file` bytes
