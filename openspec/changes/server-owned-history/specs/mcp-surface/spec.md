## MODIFIED Requirements

### Requirement: The MCP tool surface is exactly the lean set

The system SHALL expose on the MCP surface exactly twelve agent-facing tools: `create`, `update`, `delete`, `move`, `read`, `search`, `query`, `validate_vault`, `intro`, `download`, `fetch_resource`, and `feedback`. `download` and `fetch_resource` are node-/uri-scoped and vault-boundary-checked (entity-attachments, resource-retrieval), so they are safe on the agent surface. `feedback` writes only to the fixed `.a2kay/feedback/` directory (feedback-loop), so it is safe on the agent surface. Every other extant verb SHALL be CLI-only (`surfaces=("cli",)`). The removed verbs `next_id`, `convert`, `exists`, `upload`, and `sync` SHALL NOT exist on any surface (`upload` was superseded by `create(file=)` + projection, ADR 0033; that inline-bytes ingress is itself now removed, ADR 0034 — the replacement is `create(file_path=)` + the adopt sweep; `sync` was removed because the server commits every write and pushes on its own — vault-history). This invariant SHALL be enforced by a test over the routers' registered tools so an accidental re-exposure fails CI. The per-transport gating of `file_path` changes tool *parameters* only and SHALL NOT change this tool set.

#### Scenario: MCP surface lists exactly the lean set of tools

- **WHEN** the MCP-visible tools across all routers are enumerated
- **THEN** the set is exactly `{create, update, delete, move, read, search, query, validate_vault, intro, download, fetch_resource, feedback}`

#### Scenario: operator verbs are CLI-only, not on MCP

- **WHEN** the surface of `reconcile`, `list_types`, `backlinks`, `contains`, or `feedback_list` is inspected
- **THEN** each is CLI-only and absent from the MCP-visible tool set

#### Scenario: removed verbs do not exist on any surface

- **WHEN** the routers are inspected for `next_id`, `convert`, `exists`, `upload`, and `sync`
- **THEN** none of them exists on any surface

#### Scenario: The tool set is identical on every transport

- **WHEN** the MCP-visible tool set is enumerated under stdio, loopback HTTP, and a routable bind
- **THEN** all three are the same twelve tools

#### Scenario: sync is on no surface

- **WHEN** the MCP, HTTP and CLI surfaces are enumerated
- **THEN** none exposes `sync` or `synchronize`
