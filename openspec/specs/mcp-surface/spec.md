# mcp-surface Specification

## Purpose
The boundary of what a2kay exposes as MCP tools: exactly the lean set, deliberately small, because every extra tool costs an agent context and choice. `file_path` is registered only when the server and the caller share a host, and no inline byte parameter appears on any tool schema — bytes move by resource link, never through the tool call.

## Requirements

### Requirement: The MCP tool surface is exactly the lean set

The system SHALL expose on the MCP surface exactly eight agent-facing tools: `intro`, `find`,
`read`, `create`, `update`, `delete`, `attachment`, and `feedback`. `attachment` is ref-scoped
and vault-boundary-checked (entity-attachments, resource-retrieval), so it is safe on the agent
surface. `feedback` writes only to the fixed `.a2kay/feedback/` directory (feedback-loop), so it
is safe on the agent surface. Every other extant verb SHALL be off the MCP surface: CLI-only, or
CLI plus the internal job spoke. In particular `validate_vault` SHALL be a CLI operator report,
`search` SHALL be reachable from the CLI and the job spoke only (its agent-facing matching is
`find`'s `text`, vault-search), and no git or history verb SHALL exist on MCP (history's
operator verbs are CLI-only, vault-history). The removed verbs `next_id`, `convert`, `exists`,
`upload`, `sync`, `download`, `fetch_resource` and `move` SHALL NOT exist on any surface (`sync`
was removed because the server commits every write and pushes on its own — vault-history;
`download` and `fetch_resource` are merged into `attachment`; `move` is `update(parent=…)`).
This invariant SHALL be enforced by a test over the registered MCP tools so an accidental
re-exposure fails CI. The per-transport gating of `attach` changes tool *parameters* only and
SHALL NOT change this tool set.

#### Scenario: MCP surface lists exactly the lean set of tools

- **WHEN** the MCP server's tools are listed
- **THEN** the names are exactly `{intro, find, read, create, update, delete, attachment, feedback}`

#### Scenario: operator verbs are CLI-only, not on MCP

- **WHEN** the surface of `validate_vault`, `search`, `reconcile`, `list_types`, `backlinks`, `contains`, `feedback_list`, or `locate` is inspected
- **THEN** each is absent from the MCP tool list and reachable from the CLI

#### Scenario: removed verbs do not exist on any surface

- **WHEN** the routers are inspected for `next_id`, `convert`, `exists`, `upload`, `download`, `fetch_resource`, `move`, and `sync`
- **THEN** none of them exists on any surface

#### Scenario: The tool set is identical on every transport

- **WHEN** the MCP tool set is listed under stdio, loopback HTTP, and a routable bind
- **THEN** all three are the same eight tools

#### Scenario: sync is on no surface

- **WHEN** the MCP, HTTP and CLI surfaces are enumerated
- **THEN** none exposes `sync` or `synchronize`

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
No agent-facing string SHALL name a tool, parameter, kind or field that does not exist. The
strings checked are: every tool description, the connect-time instructions, `intro`'s
`user.fix`, every rendered `intro` `map.routes[].call`, and every `hint` of the error
catalogue. In each, an identifier in backticks or followed by `(` SHALL be a live MCP tool
name, a parameter of one, or a registered kind or field; in particular no string SHALL name a
verb by its dotted audit or CLI spelling (`router.verb`, such as `entity.read` or
`ontology.describe`) or by its spoke spelling (`entity_read`). Every rendered route call SHALL
also run: executed through the MCP client against a fixture vault, it returns without error.
These rules SHALL be pinned by tests over the served `list_tools()` and `intro` result.

#### Scenario: No tool lacks a description

- **WHEN** the MCP tool list is inspected
- **THEN** every tool has a non-empty description

#### Scenario: No description names a dotted verb

- **WHEN** every MCP tool description is scanned for `admin.`, `entity.`, `graph.`, `meta.`,
  `ontology.` or `search.` followed by a verb name
- **THEN** none matches

#### Scenario: Every named identifier resolves

- **GIVEN** a fixture vault with the bundled kinds and no profile kernel
- **WHEN** the tool descriptions, the instructions, `intro().user.fix`, every `intro().map.routes[].call` and every catalogue hint are scanned
- **THEN** every backticked or call-shaped identifier is one of the eight tools, a parameter of one, or a registered kind or field

#### Scenario: A stale name fails the scan

- **GIVEN** a tool description that says to call `query(...)`
- **WHEN** the scan runs
- **THEN** it fails naming the description and `query`

#### Scenario: Every route runs

- **GIVEN** the cold-vault fixture
- **WHEN** each rendered `map.routes[].call` is executed through the MCP client
- **THEN** none returns an error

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

Every MCP tool SHALL be named by its verb alone (`read`, not `entity_read`), or by the MCP name
its verb declares (`find` for the graph router's `query`). The names SHALL be unique across the
MCP surface; a collision SHALL fail server construction, not shadow a tool.

#### Scenario: No MCP tool name has a router prefix

- **WHEN** the MCP tool list is inspected
- **THEN** no tool name starts with `entity_`, `graph_`, `meta_`, `search_`, `admin_` or `ontology_`

#### Scenario: Two verbs with one MCP name refuse to compose

- **GIVEN** two routers that both mount a verb named `update` on MCP
- **WHEN** the MCP server is built
- **THEN** construction fails naming the duplicate

### Requirement: An MCP result names an entity as type/id; an argument may name it

Every MCP result that names an entity SHALL name it as `ref` in the form `type/id`. Every MCP
tool argument that addresses an entity — `ref` (`read`, `update`, `delete`, `attachment`),
`parent` (`create`, `update`, `find`), `backlinks_of` and `outgoing_of` (`find`) — SHALL accept
`type/id`, or a name: a string equal, ignoring case, to one entity's id, title, alias or legal
name. When exactly one entity answers to the name, the argument SHALL address it. When several
do, the call SHALL fail `ambiguous_ref` with `details.argument`, `details.text` and up to ten
`details.candidates` (`{ref, title}`). When none does, the call SHALL fail `not_found` with a
hint that old codes are aliases and `find(text=…)` searches. A `type/id` that names no entity
SHALL fail `not_found` and SHALL NOT be retried as a name. No MCP tool argument or result SHALL
carry a `kay://` URI.

#### Scenario: read takes a ref and returns it

- **GIVEN** a project `85` titled "Acme Rollout"
- **WHEN** `read(ref="project/85")` is called
- **THEN** the result's `ref` is `project/85`

#### Scenario: An alias one entity answers to is that entity

- **GIVEN** research `326` with alias `R189`, and no other entity answering to `R189`
- **WHEN** `read(ref="r189")` is called
- **THEN** it returns research `326` with `ref` `research/326`

#### Scenario: A name several entities answer to is ambiguous

- **GIVEN** a person and a company both titled "Northwind"
- **WHEN** `find(backlinks_of="Northwind")` is called
- **THEN** it fails `ambiguous_ref` with `details.argument == "backlinks_of"` and both refs among `details.candidates`

#### Scenario: A name nothing answers to points at find

- **WHEN** `read(ref="P999")` is called and no entity answers to `P999`
- **THEN** it fails `not_found` and its hint names `find`

#### Scenario: No result carries a kay:// URI

- **WHEN** each MCP tool is called once against a seeded vault and every result is serialized
- **THEN** no string value in any result starts with `kay://`

### Requirement: The MCP wire carries no storage vocabulary

No property named `path`, `frontmatter`, `file`, `file_path`, `old_path`, `new_path`, `args`,
`slug`, `conflict_path`, `node_uri` or `score` SHALL appear at any depth of any MCP tool's
input schema or of any MCP tool result. The check SHALL run over the live tool list the server
advertises and over one seeded call of each tool, so a field added to any nested model is
caught.

#### Scenario: The live schemas and results carry none of the storage words

- **WHEN** every input schema from `list_tools()` is walked, including nested definitions, and each tool is called once on a seeded vault
- **THEN** no property of a schema or a result has one of the eleven forbidden names

#### Scenario: A reintroduced path field fails the check

- **GIVEN** a result model gains a `path` field
- **WHEN** the vocabulary check runs
- **THEN** it fails naming the tool and the property

### Requirement: The MCP tool list stays inside a size budget

The serialized `list_tools()` result — names, descriptions, annotations and input schemas of
all eight tools — SHALL be at most 12 KB. No tool SHALL publish an `outputSchema`: results
still carry structured content, and the response models stay one per verb on every surface
(fastmcp-native-composition). A snapshot of the tool list SHALL be committed, so any change to
the agent-facing surface shows up as a reviewed diff.

#### Scenario: The tool list fits the budget

- **WHEN** `list_tools()` is serialized as compact JSON
- **THEN** it is at most 12,288 bytes

#### Scenario: No tool publishes an output schema

- **WHEN** the MCP tool list is inspected
- **THEN** no tool carries an `outputSchema`
- **AND** a call of `read` still returns structured content

#### Scenario: A surface change is a snapshot diff

- **GIVEN** a tool's description or schema changes
- **WHEN** the snapshot test runs without the snapshot being updated
- **THEN** it fails and shows the difference

### Requirement: Every MCP tool is annotated

Every MCP tool SHALL carry the MCP annotations `readOnlyHint`, `destructiveHint`,
`idempotentHint` and `openWorldHint`. `intro`, `find`, `read` and `attachment` SHALL be marked
read-only. `update` and `delete` SHALL be marked destructive. `create` and `feedback` SHALL NOT
be marked idempotent. `openWorldHint` SHALL be false on every tool.

#### Scenario: Read tools are marked read-only

- **WHEN** the annotations of `read` and `find` are inspected
- **THEN** `readOnlyHint` is true

#### Scenario: delete is marked destructive

- **WHEN** the annotations of `delete` are inspected
- **THEN** `destructiveHint` is true and `readOnlyHint` is false

### Requirement: A renderer may add HTML to a tool result's meta

The MCP server SHALL accept an optional renderer, called with the tool's MCP name and its
structured result after a successful call. When it returns HTML, the result SHALL carry it in
`_meta["a2kay/html"]`; the result's `structuredContent` and text content SHALL be exactly what
they are without a renderer. A failing call is never rendered. With no renderer registered,
no result changes.

#### Scenario: a registered renderer adds HTML beside the result

- **GIVEN** a renderer that renders `read` results
- **WHEN** `read(ref="project/1")` is called
- **THEN** the result's `_meta["a2kay/html"]` holds the HTML and its `structuredContent` equals the result without a renderer

#### Scenario: no renderer, no change

- **WHEN** the server is built without a renderer and `read` is called
- **THEN** the result carries no `a2kay/html`

### Requirement: An error's text carries its hint and details

A failed MCP tool call's text content SHALL be the envelope's `message`, then a line `Hint: <hint>`
when there is one, then a line `Details: <details as JSON>` when there are any, the details cut at
2,000 characters with a note that the structured error holds all of them. `structured_content` SHALL
keep the whole envelope.

#### Scenario: A refused delete names who links to it
- **GIVEN** `project/2`'s body links `project/1`
- **WHEN** an agent calls `delete(ref="project/1")`
- **THEN** the error text names `project/2` and carries a `Hint:` line

### Requirement: An argument the tool does not have says the tool list is stale

A tool call naming an argument the tool does not have SHALL fail `unknown_argument`, with
`details.argument` and `details.tool`, a message saying the tool has no such argument, and a hint
telling the caller to reconnect the MCP server (`/mcp` in Claude Code) to refresh its tool list.
The server SHALL NOT accept the argument, whatever its value. When the call has other argument
faults too, `unknown_argument` SHALL be the one returned.

#### Scenario: A client with a cached schema sends a removed argument

- **WHEN** `update` is called with `unset: null` beside valid arguments
- **THEN** it fails `unknown_argument` naming `unset` and `update`, and the hint names `/mcp`
