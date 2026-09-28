## MODIFIED Requirements

### Requirement: The MCP tool surface is exactly the lean set

The system SHALL expose on the MCP surface exactly ten agent-facing tools: `intro`, `search`,
`query`, `read`, `create`, `update`, `delete`, `move`, `attachment`, and `feedback`.
`attachment` is ref-scoped and vault-boundary-checked (entity-attachments, resource-retrieval),
so it is safe on the agent surface. `feedback` writes only to the fixed `.a2kay/feedback/`
directory (feedback-loop), so it is safe on the agent surface. Every other extant verb SHALL be
off the MCP surface: CLI-only, or CLI plus the internal job spoke. In particular
`validate_vault` SHALL be a CLI operator report, not an MCP tool, and no git or history verb
SHALL exist on MCP (history's operator verbs are CLI-only, vault-history). The removed verbs
`next_id`, `convert`, `exists`, `upload`, `sync`, `download` and `fetch_resource` SHALL NOT exist
on any surface (`sync` was removed because the server commits every write and pushes on its
own — vault-history; `download` and `fetch_resource` are merged into `attachment`). This invariant SHALL be enforced by a test over the registered MCP tools so an
accidental re-exposure fails CI. The per-transport gating of `attach` changes tool *parameters*
only and SHALL NOT change this tool set.

#### Scenario: MCP surface lists exactly the lean set of tools

- **WHEN** the MCP server's tools are listed
- **THEN** the names are exactly `{intro, search, query, read, create, update, delete, move, attachment, feedback}`

#### Scenario: operator verbs are CLI-only, not on MCP

- **WHEN** the surface of `validate_vault`, `reconcile`, `list_types`, `backlinks`, `contains`, `feedback_list`, or `locate` is inspected
- **THEN** each is absent from the MCP tool list and reachable from the CLI

#### Scenario: removed verbs do not exist on any surface

- **WHEN** the routers are inspected for `next_id`, `convert`, `exists`, `upload`, `download`, `fetch_resource`, and `sync`
- **THEN** none of them exists on any surface

#### Scenario: The tool set is identical on every transport

- **WHEN** the MCP tool set is listed under stdio, loopback HTTP, and a routable bind
- **THEN** all three are the same ten tools

#### Scenario: sync is on no surface

- **WHEN** the MCP, HTTP and CLI surfaces are enumerated
- **THEN** none exposes `sync` or `synchronize`

## REMOVED Requirements

### Requirement: file_path is registered only when the server and the caller share a host

**Reason**: `file_path` is storage vocabulary on the agent wire. The same capability moves to
one `attach` object, gated the same way (see "A local-file attach is registered only when the
server and the caller share a host").
**Migration**: `create(..., file_path=P, attachment_name=N)` becomes
`create(..., attach={"local_file": P, "name": N})`; the same for `update`.

## ADDED Requirements

### Requirement: A local-file attach is registered only when the server and the caller share a host

The system SHALL include the `attach` parameter — an object carrying `local_file` (a file on
the caller's and server's shared filesystem) and optional `name`, `media_type`, `role` and `storage` — in
the MCP tool schema of `create` and `update` only when the running server is reachable solely
from its own machine: the transport is stdio, or the server is bound to a loopback address.
When the server is bound to a routable interface, `attach` SHALL be absent from the tool
schema, not present-and-rejected at call time.

#### Scenario: Loopback HTTP exposes attach

- **GIVEN** the server is serving HTTP bound to `127.0.0.1`
- **WHEN** the MCP tool schema for `create` is inspected
- **THEN** it includes `attach`

#### Scenario: stdio exposes attach

- **GIVEN** the server is serving over stdio
- **WHEN** the MCP tool schema for `update` is inspected
- **THEN** it includes `attach`

#### Scenario: A routable bind hides attach

- **GIVEN** the server is serving HTTP bound to a non-loopback address
- **WHEN** the MCP tool schemas for `create` and `update` are inspected
- **THEN** neither includes `attach`
- **AND** the tool set is otherwise unchanged

### Requirement: MCP tool names carry no router prefix

Every MCP tool SHALL be named by its verb alone (`read`, not `entity_read`). The names SHALL be
unique across the MCP surface; a collision SHALL fail server construction, not shadow a tool.

#### Scenario: No MCP tool name has a router prefix

- **WHEN** the MCP tool list is inspected
- **THEN** no tool name starts with `entity_`, `graph_`, `meta_`, `search_`, `admin_` or `ontology_`

#### Scenario: Two verbs with one MCP name refuse to compose

- **GIVEN** two routers that both mount a verb named `update` on MCP
- **WHEN** the MCP server is built
- **THEN** construction fails naming the duplicate

### Requirement: An MCP address is spelled type/id

Every MCP tool argument that addresses an entity (`ref`, `parent`, `backlinks_of`,
`outgoing_of`) SHALL take the form `type/id`. Every MCP result that names an entity SHALL name it
as `ref` in the same form. No MCP tool argument or result SHALL carry a `kay://` URI.

#### Scenario: read takes a ref and returns it

- **GIVEN** a project `85` titled "Acme Rollout"
- **WHEN** `read(ref="project/85")` is called
- **THEN** the result's `ref` is `project/85`

#### Scenario: No result carries a kay:// URI

- **WHEN** each MCP tool is called once against a seeded vault and every result is serialized
- **THEN** no string value in any result starts with `kay://`

### Requirement: The MCP wire carries no storage vocabulary

No property named `path`, `frontmatter`, `file`, `file_path`, `old_path`, `new_path`, `args`,
`slug`, `conflict_path` or `node_uri` SHALL appear at any depth of any MCP tool's input or
output schema. The check SHALL run over the live tool list the server advertises, so a field
added to any nested model is caught.

#### Scenario: The live schemas carry none of the storage words

- **WHEN** every input and output schema from `list_tools()` is walked, including nested definitions
- **THEN** no property has one of the ten forbidden names

#### Scenario: A reintroduced path field fails the check

- **GIVEN** a result model gains a `path` field
- **WHEN** the vocabulary check runs
- **THEN** it fails naming the tool and the property

### Requirement: The MCP tool list stays inside a size budget

The serialized `list_tools()` result — names, descriptions, annotations, input and output
schemas of all ten tools — SHALL be at most 12 KB. A snapshot of it SHALL be committed, so any
change to the agent-facing surface shows up as a reviewed diff.

#### Scenario: The tool list fits the budget

- **WHEN** `list_tools()` is serialized as compact JSON
- **THEN** it is at most 12,288 bytes

#### Scenario: A surface change is a snapshot diff

- **GIVEN** a tool's description or schema changes
- **WHEN** the snapshot test runs without the snapshot being updated
- **THEN** it fails and shows the difference

### Requirement: Every MCP tool is described and annotated

Every MCP tool SHALL carry a non-empty agent-facing description and the MCP annotations
`readOnlyHint`, `destructiveHint`, `idempotentHint` and `openWorldHint`. `intro`, `search`,
`query`, `read` and `attachment` SHALL be marked read-only. `update` and `delete` SHALL be marked
destructive. `openWorldHint` SHALL be false on every tool.

#### Scenario: No tool lacks a description

- **WHEN** the MCP tool list is inspected
- **THEN** every tool has a non-empty description

#### Scenario: Read tools are marked read-only

- **WHEN** the annotations of `read` and `search` are inspected
- **THEN** `readOnlyHint` is true

#### Scenario: delete is marked destructive

- **WHEN** the annotations of `delete` are inspected
- **THEN** `destructiveHint` is true and `readOnlyHint` is false
