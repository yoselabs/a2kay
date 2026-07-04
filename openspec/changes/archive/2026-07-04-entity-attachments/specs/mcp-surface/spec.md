## RENAMED Requirements

- FROM: `### Requirement: The MCP tool surface is exactly the lean ten`
- TO: `### Requirement: The MCP tool surface is exactly the lean set`

## MODIFIED Requirements

### Requirement: The MCP tool surface is exactly the lean set

The system SHALL expose on the MCP surface exactly eleven agent-facing tools: `create`, `update`, `delete`, `move`, `read`, `search`, `query`, `validate_vault`, `sync`, `intro`, and `download`. `download` is node-scoped and vault-boundary-checked (entity-attachments), so it is safe on the agent surface. Every other extant verb SHALL be CLI-only (`surfaces=("cli",)`), and the removed verb `next_id` SHALL NOT exist. `exists` is retained CLI-only (the job context relies on it for a cheap existence check); it is absent from the MCP surface. This invariant SHALL be enforced by a test over the routers' registered tools so an accidental re-exposure fails CI.

#### Scenario: MCP surface lists exactly the lean set of tools

- **WHEN** the MCP-visible tools across all routers are enumerated
- **THEN** the set is exactly `{create, update, delete, move, read, search, query, validate_vault, sync, intro, download}`

#### Scenario: operator verbs are CLI-only, not on MCP

- **WHEN** the surface of `convert`, `reconcile`, `list_kinds`, `backlinks`, `contains`, `exists`, or `upload` is inspected
- **THEN** each is CLI-only and absent from the MCP-visible tool set

#### Scenario: next_id is removed

- **WHEN** the routers are inspected for `next_id`
- **THEN** the verb exists on no surface
