# mcp-surface Specification

## Purpose
The boundary of what a2kay exposes as MCP tools: exactly the lean set, deliberately small, because every extra tool costs an agent context and choice. `file_path` is registered only when the server and the caller share a host, and no inline byte parameter appears on any tool schema — bytes move by resource link, never through the tool call.

## Requirements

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

### Requirement: file_path is registered only when the server and the caller share a host

The system SHALL include the `file_path` parameter in the MCP tool schema of `create` and
`update` only when the running server is reachable solely from its own machine — that is,
when the transport is stdio, or the server is bound to a loopback address. When the server
is bound to a routable interface, `file_path` SHALL be **absent from the tool schema**, not
present-and-rejected at call time, so the model never sees a parameter that would read a
remote server's filesystem.

This supersedes the narrower "stdio only" gate in ADR 0034 clause ①. The ADR's intent —
the file is already on the same machine — is preserved; the test for it widens because the
owner daemon serves loopback HTTP, which satisfies that intent and which stdio alone no
longer covers.

#### Scenario: Loopback HTTP exposes file_path

- **GIVEN** the server is serving HTTP bound to `127.0.0.1`
- **WHEN** the MCP tool schema for `create` is inspected
- **THEN** it includes `file_path`

#### Scenario: stdio exposes file_path

- **GIVEN** the server is serving over stdio
- **WHEN** the MCP tool schema for `update` is inspected
- **THEN** it includes `file_path`

#### Scenario: A routable bind hides file_path

- **GIVEN** the server is serving HTTP bound to a non-loopback address
- **WHEN** the MCP tool schemas for `create` and `update` are inspected
- **THEN** neither includes `file_path`
- **AND** the tool set is otherwise unchanged

### Requirement: No inline byte parameter appears on any MCP tool schema

The system SHALL NOT expose an inline bytes parameter on any MCP-visible tool. Bytes cross
into the vault only by a path the server reads itself or by the drop-directory adopt sweep.

#### Scenario: create and update carry no bytes parameter

- **WHEN** the MCP tool schemas for `create` and `update` are inspected on any transport
- **THEN** neither declares a `file` parameter of byte or base64-string type

### Requirement: A verb's surfaces are checked when it is declared

The verb decorators (`read`, `write`, `list_`) SHALL accept only the surface names `mcp`, `api`
and `cli`. Any other name, or an empty surface list, SHALL raise `ValueError` when the decorator
is applied, naming the rejected value and the allowed set — never mount the verb on fewer surfaces
than it lists. Surface names SHALL be typed as a `Literal`, so a type checker flags an unknown name
at the call site.

#### Scenario: A typo is refused at declaration

- **GIVEN** a verb declared with `surfaces=("mpc",)`
- **WHEN** the decorator is applied
- **THEN** it raises `ValueError` naming `mpc` and the allowed `mcp`, `api`, `cli`

#### Scenario: An empty surface list is refused

- **GIVEN** a verb declared with `surfaces=()`
- **WHEN** the decorator is applied
- **THEN** it raises `ValueError`

#### Scenario: Known names still mount in canonical order

- **GIVEN** a verb declared with `surfaces=("cli", "api")`
- **WHEN** the decorator is applied
- **THEN** the verb mounts on `api` and `cli`, in that order

### Requirement: A tool description names only tools an agent can call

Every MCP tool SHALL carry a non-empty description; the description is the verb's docstring.
A description SHALL NOT name another tool by its dotted audit or CLI spelling
(`router.verb`, such as `entity.read` or `ontology.describe`): MCP names are `{router}_{leaf}`,
and several dotted verbs are on no MCP surface at all. Both rules SHALL be pinned by a test over
the served `list_tools()`.

#### Scenario: No tool lacks a description

- **WHEN** the MCP tool list is inspected
- **THEN** every tool has a non-empty description

#### Scenario: No description names a dotted verb

- **WHEN** every MCP tool description is scanned for `admin.`, `entity.`, `graph.`, `meta.`,
  `ontology.` or `search.` followed by a verb name
- **THEN** none matches

### Requirement: Every error an MCP tool returns carries a catalogue code

Every failed MCP tool call SHALL return an error result whose structured content is
`{"error": <envelope v2>}` with a `code` from the error catalogue, and whose text content is
the envelope's `message`. No failure — typed, untyped, or a file that cannot be parsed —
SHALL reach the MCP client as an error without that envelope. This SHALL be enforced by a
test that drives each MCP tool into its failure paths and checks every returned code against
the catalogue.

#### Scenario: A failing tool returns a catalogued code

- **WHEN** any MCP tool fails
- **THEN** the result is an error whose structured content holds an envelope v2
- **AND** its `code` is listed in the catalogue

#### Scenario: An untyped failure still carries the envelope

- **GIVEN** a tool whose body raises a plain `ValueError`
- **WHEN** an MCP client calls it
- **THEN** the result is an error with `code == "internal_error"` and a `trace_id`, not a masked tool error
