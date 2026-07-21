# mcp-surface Specification

## Purpose
TBD - created by archiving change lean-mcp-surface. Update Purpose after archive.
## Requirements
### Requirement: The MCP tool surface is exactly the lean set

The system SHALL expose on the MCP surface exactly thirteen agent-facing tools: `create`, `update`, `delete`, `move`, `read`, `search`, `query`, `validate_vault`, `sync`, `intro`, `download`, `fetch_resource`, and `feedback`. `download` and `fetch_resource` are node-/uri-scoped and vault-boundary-checked (entity-attachments, resource-retrieval), so they are safe on the agent surface. `feedback` writes only to the fixed `.a2kay/feedback/` directory (feedback-loop), so it is safe on the agent surface. Every other extant verb SHALL be CLI-only (`surfaces=("cli",)`). The removed verbs `next_id`, `convert`, `exists`, and `upload` SHALL NOT exist on any surface (`upload` is superseded by `create(file=)` + projection, ADR 0033). This invariant SHALL be enforced by a test over the routers' registered tools so an accidental re-exposure fails CI.

#### Scenario: MCP surface lists exactly the lean set of tools

- **WHEN** the MCP-visible tools across all routers are enumerated
- **THEN** the set is exactly `{create, update, delete, move, read, search, query, validate_vault, sync, intro, download, fetch_resource, feedback}`

#### Scenario: operator verbs are CLI-only, not on MCP

- **WHEN** the surface of `reconcile`, `list_types`, `backlinks`, `contains`, or `feedback_list` is inspected
- **THEN** each is CLI-only and absent from the MCP-visible tool set

#### Scenario: removed verbs do not exist on any surface

- **WHEN** the routers are inspected for `next_id`, `convert`, `exists`, and `upload`
- **THEN** none of them exists on any surface

