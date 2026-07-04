# mcp-surface Specification

## Purpose
TBD - created by archiving change lean-mcp-surface. Update Purpose after archive.
## Requirements
### Requirement: The MCP tool surface is exactly the lean ten

The system SHALL expose on the MCP surface exactly ten agent-facing tools: `create`, `update`, `delete`, `move`, `read`, `search`, `query`, `validate_vault`, `sync`, and `intro`. Every other extant verb SHALL be CLI-only (`surfaces=("cli",)`), and the removed verbs `exists` and `next_id` SHALL NOT exist. This invariant SHALL be enforced by a test over the routers' registered tools so an accidental re-exposure fails CI.

#### Scenario: MCP surface lists exactly the ten tools

- **WHEN** the MCP-visible tools across all routers are enumerated
- **THEN** the set is exactly `{create, update, delete, move, read, search, query, validate_vault, sync, intro}`

#### Scenario: operator verbs are CLI-only, not on MCP

- **WHEN** the surface of `convert`, `reconcile`, `list_kinds`, `backlinks`, `contains`, `upload`, or `download` is inspected
- **THEN** each is CLI-only and absent from the MCP-visible tool set

#### Scenario: removed verbs are gone

- **WHEN** the routers are inspected for `exists` and `next_id`
- **THEN** neither verb exists on any surface

