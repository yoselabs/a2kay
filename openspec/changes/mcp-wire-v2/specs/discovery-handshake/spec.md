## MODIFIED Requirements

### Requirement: MetaRouter exposes a discovery `intro` verb

The system SHALL expose a top-level `MetaRouter` (slug `meta`) alongside the foundation
routers. It SHALL provide one read verb, `intro`, with the signature
`intro(sections: list[str] | None = None, detail: bool = False, max_entities_per_section: int = 5)`,
exposed as the MCP tool `intro` and the CLI command `a2kay meta intro`. The MetaRouter MUST NOT
exceed the ≤6 top-level router cap.

#### Scenario: intro is registered and callable on all surfaces

- **WHEN** the app is built
- **THEN** the MCP tool list contains `intro`
- **AND** `a2kay meta intro` resolves on the CLI

#### Scenario: intro returns a typed manifest, not a loose dict

- **WHEN** `intro` is called with default arguments
- **THEN** it returns a Pydantic response model (an `IntroResult`) whose fields
  are the requested sections
- **AND** the result validates against the declared response schema

### Requirement: intro is self-orienting via its own tool description

Discovery MUST NOT depend on any client honoring the advisory MCP `server.instructions` field.
The `intro` tool SHALL carry a concise, self-orienting description that tells a cold agent this
is the call to make first to learn the knowledge base's kinds, how an entity is addressed
(`type/id`), and active context. The description SHALL NOT mention files, paths, folders,
frontmatter or ID/path conventions.

#### Scenario: intro advertises itself as the orientation entry point

- **WHEN** the `intro` tool's description is inspected
- **THEN** it states that calling `intro` first orients the agent
- **AND** it names what it returns (kinds, addressing, active context)
- **AND** it contains none of the words `path`, `file`, `folder`, `frontmatter`

#### Scenario: discovery does not require server.instructions

- **WHEN** the MCP server is built without any `server.instructions` value
- **THEN** `intro` is still listed in the flat tool catalog and callable
- **AND** orientation is fully available through calling `intro`

### Requirement: a2kay populates the MCP server-instructions connect-time pitch

a2kay SHALL populate the MCP server's advisory `instructions` field with a concise connect-time
pitch that advises an agent to call `intro` first to learn the knowledge base's kinds, how to
address an entity (`type/id`), its skills and active context, and to report friction with the
`feedback` tool when a tool or response is unhandy, confusing, or missing. The pitch SHALL NOT
teach file, path or ID/path conventions. The pitch SHALL be a fixed, deterministic value
assembled at build time with no file I/O and no LLM call.

This nudge SHALL be best-effort and additive: an agent reaching `intro` through the flat tool
catalog and its self-orienting description remains fully sufficient. The pitch SHALL be sourced
from a fixed value internal to a2kay, NOT from `.a2kay/prompt.md`.

The environment SHALL win over a2kay's default: when `A2KAY_MCP_INSTRUCTIONS` is set, that value
SHALL be used; a2kay SHALL supply its default pitch only when it is unset.

#### Scenario: the built app advertises the connect-time pitch by default

- **WHEN** the MCP server is built without an `A2KAY_MCP_INSTRUCTIONS` environment override
- **THEN** its `instructions` value is non-empty
- **AND** it advises the agent to call `intro` first
- **AND** it advises the agent to report friction with `feedback`
- **AND** it does not contain the words `path` or `ID and path conventions`

#### Scenario: an environment override wins over the default

- **GIVEN** `A2KAY_MCP_INSTRUCTIONS` is set in the environment to a custom value
- **WHEN** the MCP server is built
- **THEN** its `instructions` equals the environment value

#### Scenario: the pitch is decoupled from prompt.md and from intro behavior

- **WHEN** the connect-time pitch is assembled
- **THEN** it does not read `.a2kay/prompt.md`
- **AND** `intro` behaves identically with or without the pitch populated

#### Scenario: discovery still works when a client ignores server.instructions

- **WHEN** an MCP client that does not surface `server.instructions` connects
- **THEN** `intro` and `feedback` are listed in the flat tool catalog and callable

### Requirement: intro surfaces the available types with their when_to_use triggers

The `intro` verb SHALL surface the registered entity types as a routing menu: each type's name
paired with its `when_to_use` trigger. This is a prescriptive routing aid — it tells the agent
*when* to reach for a type — and deliberately carries neither per-type field detail nor where
the type's files live.

Structural write-time detail — a type's `shape`, its `required_relations` count, and its
`composition` cardinalities — SHALL be omitted at L0 and returned at L1 (`detail=True`).

The menu reflects the currently registered types, so a vault that adds or overrides a type sees
it here.

#### Scenario: intro lists each type with its trigger

- **WHEN** `intro` is invoked on a fresh instance
- **THEN** its output includes each shipped type paired with that type's `when_to_use` trigger
- **AND** it includes no per-type field schema and no location

#### Scenario: structural detail is L1-only

- **WHEN** `intro` is invoked without `detail`
- **THEN** no type entry carries `shape`, `required_relations`, or `composition`
- **WHEN** `intro` is invoked with `detail=True`
- **THEN** every type entry carries them

### Requirement: The L0 manifest stays inside a bounded budget

The default (L0) `intro` manifest SHALL serialize below a fixed char ceiling, and the
registered-type menu SHALL account for less than 60% of it. The `intro` tool's declared output
schema SHALL be at most 3 KB of compact JSON, down from the measured 9 KB, so the manifest's
shape does not dominate the tool list's size budget.

#### Scenario: the default manifest fits the budget

- **GIVEN** a vault with the shipped ontology and entities present
- **WHEN** `intro` is called with no arguments
- **THEN** the serialized result is below the ceiling
- **AND** the `ontology` section is less than 60% of it

#### Scenario: the intro output schema is small

- **WHEN** the `intro` tool's output schema is serialized as compact JSON
- **THEN** it is at most 3,072 bytes

## REMOVED Requirements

### Requirement: intro assembles an IMA-style multi-module manifest

**Reason**: It keeps `where_to_look` (where each type's files live) available and each type's location on its `ontology` entry; both are storage, not what an agent works with. (Its sync element was already removed by `server-owned-history`; this replacement keeps that removal.) Replaced by "intro assembles a multi-module manifest of entities, not files".
**Migration**: `sections=["where_to_look"]` has no replacement for agents; operators use `a2kay admin locate <type/id>`. Sync health moved to the operator surfaces with `server-owned-history`.

## ADDED Requirements

### Requirement: intro assembles a multi-module manifest of entities, not files

`intro` SHALL assemble its result from existing sources only — it MUST NOT introduce new
persisted state. The section taxonomy SHALL be: `copilot` (from `.a2kay/prompt.md`), `user`
(from the profile kernel plus its distilled overlay when present), `memory` (recently-touched
entities / active focus), `skills` (the `.a2kay/skills/` index), `ontology` (each registered
type as a routing line), `stats` (node count per **non-empty** type, total broken_refs, and
`unindexed_files`), `constitution` (the ingestion constitution's `global` rules plus the list of
its non-`global` scope headings), `inbox`, and `verification`.

There SHALL be no `where_to_look` section: where a type's files live is storage, and an agent
addresses entities by `type/id`. No section SHALL carry a vault path: `memory` and `inbox` rows
name entities by `ref` and `title`, and `verification` rows name statements and evidence by
`ref`.

`stats.unindexed_files` SHALL count markdown files in the vault that are not entities (not
indexed as a graph node and not an overlay, feedback record or `.a2kay/` file), so an agent can
tell the owner that content exists which search and query cannot reach.

The `stats.per_type` list SHALL include only kinds with a non-zero node count; `nodes_total`
still counts every node.

When `sections` is provided, only the named sections SHALL be assembled. When
`.a2kay/constitution.md` is absent, the `constitution` section SHALL be null.

`intro` SHALL NOT include a git, sync or history element: history is server-owned and its
health is an operator concern (`server-owned-history`).

#### Scenario: default call returns all sections

- **WHEN** `intro` is called with `sections=None`
- **THEN** the result contains `copilot`, `user`, `memory`, `skills`, `ontology`, `stats`, and `constitution`
- **AND** it has no `where_to_look` member

#### Scenario: section filter narrows the manifest

- **WHEN** `intro` is called with `sections=["ontology", "stats"]`
- **THEN** only `ontology` and `stats` are populated
- **AND** unrequested sections are absent or null

#### Scenario: ontology section lists each registered type once

- **WHEN** the vault has types registered in the ontology store
- **THEN** the `ontology` section contains one entry per type
- **AND** each entry carries the type name and its `when_to_use`, and no location

#### Scenario: stats reflect the live graph

- **WHEN** the graph holds N nodes and B broken references
- **THEN** `stats` reports per-type node counts summing to N
- **AND** `stats` reports a broken_refs total of B
- **AND** `stats.per_type` contains no row whose count is zero

#### Scenario: stats count markdown that is no entity

- **GIVEN** a vault with two entities and three markdown files that match no kind
- **WHEN** `intro` is called
- **THEN** `stats.unindexed_files` is 3

#### Scenario: recent entities carry refs, not paths

- **GIVEN** a recently updated project `85` titled "Acme Rollout"
- **WHEN** `intro` is called
- **THEN** the `memory` section lists it as `ref="project/85"` with its title and no path

#### Scenario: constitution section carries the global rules and the scope spine

- **WHEN** `.a2kay/constitution.md` has a `## global` section and a `## statements` section, and `intro` is called
- **THEN** the `constitution` section contains the `global` section body
- **AND** it lists `statements` among the scope headings
- **AND** it does NOT include the full body of non-`global` sections

#### Scenario: absent constitution file yields a null section

- **WHEN** `.a2kay/constitution.md` does not exist and `intro` is called with `sections=None`
- **THEN** the `constitution` section is null
- **AND** no error is raised

#### Scenario: intro carries no history element

- **WHEN** `intro` is called in a git-tracked vault, or in one that is not a git repository
- **THEN** the result has no sync, git or history member
- **AND** the call does not raise
