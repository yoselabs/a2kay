## ADDED Requirements

### Requirement: MetaRouter exposes a discovery `intro` verb

The system SHALL expose a top-level `MetaRouter` (slug `meta`) registered on the
a2kit App alongside the foundation routers. It SHALL provide one read verb in
v0.1, `intro`, with the signature
`intro(sections: list[str] | None = None, detail: bool = False, max_entities_per_section: int = 5)`,
exposed on MCP, API, and CLI. The MetaRouter MUST NOT exceed the ≤6 top-level
router cap (it is the 5th).

#### Scenario: intro is registered and callable on all surfaces

- **WHEN** the app is built and the `meta` router's verbs are enumerated
- **THEN** an `intro` verb is present
- **AND** it is exposed to MCP, API, and CLI (`a2kay meta intro` resolves)

#### Scenario: intro returns a typed manifest, not a loose dict

- **WHEN** `intro` is called with default arguments
- **THEN** it returns a Pydantic response model (an `IntroResult`) whose fields
  are the requested sections
- **AND** the result validates against the declared response schema

### Requirement: intro assembles an IMA-style multi-module manifest

`intro` SHALL assemble its result from existing sources only — it MUST NOT
introduce new persisted state. The default section taxonomy SHALL be: `copilot`
(from `.a2kay/prompt.md`), `user` (from `Profile/me.md` plus
`Profile/me.distilled.md` when present), `memory` (recently-touched entities /
active focus), `skills` (the `.a2kay/skills/` index), `ontology` (each
registered kind with its `file_pattern`, summarized to one line), `where_to_look`
(derived from kind `file_pattern`s), and `stats` (node count per kind and total
broken_refs). When `sections` is provided, only the named sections SHALL be
assembled.

#### Scenario: default call returns all sections

- **WHEN** `intro` is called with `sections=None`
- **THEN** the result contains `copilot`, `user`, `memory`, `skills`,
  `ontology`, `where_to_look`, and `stats`

#### Scenario: section filter narrows the manifest

- **WHEN** `intro` is called with `sections=["ontology", "stats"]`
- **THEN** only `ontology` and `stats` are populated
- **AND** unrequested sections are absent or null

#### Scenario: ontology section lists each registered kind once

- **WHEN** the vault has kinds registered in the ontology store
- **THEN** the `ontology` section contains one entry per kind
- **AND** each entry carries the kind name and its `file_pattern`

#### Scenario: stats reflect the live graph

- **WHEN** the graph holds N nodes and B broken references
- **THEN** `stats` reports per-kind node counts summing to N
- **AND** `stats` reports a broken_refs total of B

### Requirement: intro enforces progressive-disclosure token tiers

`intro` SHALL bound its output by tier. At L0 (`detail=False`, the default) the
manifest SHALL target ≈400 tokens: per-section entity lists MUST be truncated to
at most `max_entities_per_section`, and prose sources MUST be summarized or
head-truncated rather than dumped whole. At L1 (`detail=True`) the manifest MAY
expand to ≈1.5K tokens with fuller section bodies. Deeper detail (L2+) SHALL be
obtained through follow-up CRUD/graph verbs, not through `intro`.

#### Scenario: L0 truncates entity lists

- **WHEN** a section has more candidate entities than `max_entities_per_section`
- **AND** `intro` is called with `detail=False`
- **THEN** that section lists at most `max_entities_per_section` entities
- **AND** indicates that more exist (e.g. a truncated/total count)

#### Scenario: detail flag expands bodies

- **WHEN** `intro` is called with `detail=True`
- **THEN** prose sections (`copilot`, `user`) carry fuller content than the L0
  head-truncated form

### Requirement: intro degrades gracefully when sources are missing or stubs

`intro` SHALL NOT fail when optional sources are absent or are unregenerated
stubs. When `Profile/me.distilled.md` or a `context` overlay does not exist or is
a placeholder stub, `intro` SHALL fall back to the hand-authored kernel
(`Profile/me.md`, `.a2kay/prompt.md`) or omit the affected sub-content. A vault
with no profile, no skills, and no custom prompt SHALL still produce a valid
manifest (ontology + stats + the prompt stub).

#### Scenario: missing profile does not error

- **WHEN** `Profile/me.md` does not exist
- **THEN** `intro` returns a valid manifest with the `user` section empty or null
- **AND** no exception is raised

#### Scenario: stub distilled overlay falls back to kernel

- **WHEN** `Profile/me.distilled.md` is absent or a placeholder stub
- **AND** `Profile/me.md` exists
- **THEN** the `user` section is sourced from the kernel `me.md`

#### Scenario: empty vault still introduces itself

- **WHEN** the vault has only the bootstrap ontology and the prompt stub
- **THEN** `intro` returns a manifest with populated `ontology`, `stats`, and
  `copilot` sections

### Requirement: intro is self-orienting via its own tool description

Discovery MUST NOT depend on any client honoring the advisory MCP
`server.instructions` field. The `intro` verb SHALL carry a concise,
self-orienting tool description (the docstring surfaced to the agent) that tells
a cold agent this is the call to make first to learn the knowledge base's
ontology, ID/path conventions, and active context. Because a2kay serves with the
flat tool catalog (`code_mode=False`), this description is always visible to the
agent without relying on the connect-time instructions nudge.

#### Scenario: intro advertises itself as the orientation entry point

- **WHEN** the `intro` verb's description/docstring is inspected
- **THEN** it states that calling `intro` first orients the agent
- **AND** it names what it returns (ontology, conventions, where to look)

#### Scenario: discovery does not require server.instructions

- **WHEN** the MCP server is built without any `server.instructions` value
- **THEN** `intro` is still listed in the flat tool catalog and callable
- **AND** orientation is fully available through calling `intro`
