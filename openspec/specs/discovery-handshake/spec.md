# discovery-handshake Specification

## Purpose
The `intro` verb on the MetaRouter — how an agent that has just connected learns what this vault is, what types it has, and what it should do next. The manifest is IMA-style and multi-module, enforcing progressive-disclosure token tiers so the first tier stays inside a bounded budget and deeper detail is fetched only when asked for. It degrades gracefully when a source is missing or a stub, carries nothing about git (history is the server's), and is self-orienting through its own tool description, so a cold agent needs no out-of-band instructions.

## Requirements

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
registered type as a routing line), `stats` (node count per **non-empty** type
and total broken_refs), and `constitution` (the ingestion constitution's
`global` rules plus the list of its non-`global` scope headings, from
`.a2kay/constitution.md`).

The `where_to_look` section SHALL NOT appear in the default L0 manifest — each
type's location rides on its `ontology` entry instead — but SHALL be assembled
when named explicitly in `sections` or when `detail` is set, so no caller that
depends on it loses it.

The `stats.per_type` list SHALL include only kinds with a non-zero node count;
`nodes_total` still counts every node. A registered-but-unused kind is already
visible in the `ontology` menu, so a `count: 0` row adds bytes without adding
information.

When `sections` is provided, only the named sections SHALL be assembled. When
`.a2kay/constitution.md` is absent, the `constitution` section SHALL be null (a
missing constitution is not an error).

`intro` SHALL NOT include a git, sync or history element: history is server-owned and
its health is an operator concern.

#### Scenario: default call returns all sections

- **WHEN** `intro` is called with `sections=None`
- **THEN** the result contains `copilot`, `user`, `memory`, `skills`,
  `ontology`, `stats`, and `constitution`
- **AND** `where_to_look` is absent

#### Scenario: where_to_look is still available when asked for

- **WHEN** `intro` is called with `sections=["where_to_look"]`
- **THEN** the `where_to_look` section is populated

#### Scenario: section filter narrows the manifest

- **WHEN** `intro` is called with `sections=["ontology", "stats"]`
- **THEN** only `ontology` and `stats` are populated
- **AND** unrequested sections are absent or null

#### Scenario: ontology section lists each registered type once

- **WHEN** the vault has types registered in the ontology store
- **THEN** the `ontology` section contains one entry per type
- **AND** each entry carries the type name and its location

#### Scenario: stats reflect the live graph

- **WHEN** the graph holds N nodes and B broken references
- **THEN** `stats` reports per-type node counts summing to N
- **AND** `stats` reports a broken_refs total of B
- **AND** `stats.per_type` contains no row whose count is zero

#### Scenario: constitution section carries the global rules and the scope spine

- **WHEN** `.a2kay/constitution.md` has a `## global` section and a `## statements`
  section, and `intro` is called
- **THEN** the `constitution` section contains the `global` section body
- **AND** it lists `statements` among the scope headings
- **AND** it does NOT include the full body of non-`global` sections (those are the
  write-time slice, delivered by `ontology.describe`)

#### Scenario: absent constitution file yields a null section

- **WHEN** `.a2kay/constitution.md` does not exist and `intro` is called with
  `sections=None`
- **THEN** the `constitution` section is null
- **AND** no error is raised

#### Scenario: intro reports a non-repo vault without erroring

- **WHEN** `intro` is called in a vault that is not a git repository
- **THEN** the result has no sync, git or history section, as in a git-tracked vault
- **AND** the call does not raise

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
- **THEN** `intro` returns a valid manifest whose `user` section has status `missing` (or `fallback`) and a `fix`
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

### Requirement: a2kay populates the MCP server-instructions connect-time pitch

a2kay SHALL populate the MCP server's advisory `instructions` field (a2kit's `mcp.instructions`, threaded into FastMCP) with a concise connect-time pitch that advises an agent to call `intro` first to learn the knowledge base's ontology, conventions, skills, and active context, and to report friction via `meta.feedback` when a verb or response is unhandy, confusing, or missing. The pitch SHALL be a fixed, deterministic value assembled at App-build time with no file I/O and no LLM call.

This nudge SHALL be best-effort and additive: it MUST NOT weaken the existing guarantee that discovery does not depend on `server.instructions` (an agent reaching `intro` through the flat tool catalog and its self-orienting description remains fully sufficient). The `meta.feedback` nudge is likewise best-effort: the verb remains discoverable and callable through the flat tool catalog and its own docstring without the pitch. The pitch SHALL be sourced from a fixed value internal to a2kay, NOT from `.a2kay/prompt.md` (which feeds the long-form `copilot` section of `intro`).

The environment SHALL win over a2kay's default: when `A2KIT_MCP__INSTRUCTIONS` is set, that value SHALL be used and a2kay SHALL NOT overwrite it; a2kay SHALL supply its default pitch only when the loaded configuration left `instructions` unset.

#### Scenario: the built app advertises the connect-time pitch by default

- **WHEN** the a2kay App is built without any `A2KIT_MCP__INSTRUCTIONS` environment override
- **THEN** the App's MCP configuration carries a non-empty `instructions` value
- **AND** that value advises the agent to call `intro` first
- **AND** that value advises the agent to report friction via `meta.feedback`

#### Scenario: an environment override wins over the default

- **GIVEN** `A2KIT_MCP__INSTRUCTIONS` is set in the environment to a custom value
- **WHEN** the a2kay App is built
- **THEN** the App's MCP `instructions` equals the environment value
- **AND** a2kay does not overwrite it with its default pitch

#### Scenario: the pitch is decoupled from prompt.md and from intro behavior

- **WHEN** the connect-time pitch is assembled
- **THEN** it does not read `.a2kay/prompt.md`
- **AND** the `intro` verb, the `copilot` section it serves, and `services/discovery.py` behave identically with or without the pitch populated

#### Scenario: discovery still works when a client ignores server.instructions

- **WHEN** an MCP client that does not surface `server.instructions` connects
- **THEN** `intro` is still listed in the flat tool catalog and callable
- **AND** `meta.feedback` is still listed in the flat tool catalog and callable
- **AND** orientation remains fully available through calling `intro`

### Requirement: intro surfaces the available types with their when_to_use triggers

The `intro` verb SHALL surface the registered entity types as a routing menu: each
type's name paired with its `when_to_use` trigger and the location its files live in.
This is a prescriptive routing aid — it tells the agent *when* to reach for a type and
*where* it goes — and deliberately does not carry per-type field/schema detail (that
stays behind `ontology.describe`).

Structural write-time detail — a type's `shape` and its `composition` cardinalities (read
from the type's `children:`) — SHALL be omitted at L0 and returned at L1 (`detail=True`).
The L1 structure SHALL NOT carry a `required_relations` count; the old key is replaced by
`children:`, whose minimums `composition` already shows.
Choosing a kind needs the trigger; shaping the entity needs the structure, and that is a
later step with its own verb.

The menu reflects the currently registered types, so a vault that adds or overrides a
type sees it here.

#### Scenario: intro lists each type with its trigger

- **WHEN** `intro` is invoked on a fresh instance
- **THEN** its output includes each shipped type paired with that type's `when_to_use`
  trigger and the location its files live in
- **AND** it does not include per-type field schemas

#### Scenario: structural detail is L1-only

- **WHEN** `intro` is invoked without `detail`
- **THEN** no type entry carries `shape` or `composition`
- **WHEN** `intro` is invoked with `detail=True`
- **THEN** every type entry carries them

### Requirement: The L0 manifest stays inside a bounded budget

The default (L0) `intro` manifest SHALL serialize below a fixed char ceiling, and the
registered-type menu SHALL account for less than 60% of it. The share is asserted
alongside the total because a bare total records only *that* the budget broke; the
share attributes *what* broke it, which is what three successive ceiling raises failed
to do.

#### Scenario: the default manifest fits the budget

- **GIVEN** a vault with the shipped ontology and entities present
- **WHEN** `intro` is called with no arguments
- **THEN** the serialized result is below the ceiling
- **AND** the `ontology` section is less than 60% of it

### Requirement: intro shows open asks

`meta.intro` SHALL offer an `asks` section: the number of open asks at L0, and at L1 (`detail=True`)
the asks themselves (id, question, about, asked_by), oldest first, capped at
`max_entities_per_section` with shown-versus-total. It SHALL report zero when none are open. The
`inbox` and `verification` sections SHALL NOT exist.

#### Scenario: intro counts open asks

- **GIVEN** three open asks
- **WHEN** `meta.intro` is called without `detail`
- **THEN** the `asks` section reports a total of three and lists none

#### Scenario: intro lists open asks at L1

- **GIVEN** three open asks and one answered ask
- **WHEN** `meta.intro(detail=True)` is called
- **THEN** the `asks` section lists the three open asks

### Requirement: A fixed-path kind's location is its file

The location `intro` shows for a kind SHALL be the fixed head of its file pattern, ending in `/`
when the pattern has a placeholder. A pattern with no placeholder names one file and SHALL be
shown whole, with no trailing `/`.

#### Scenario: A singleton kind points at its file

- **GIVEN** a kind whose file pattern is `Profile/me.md`
- **WHEN** `intro` lists it
- **THEN** its location is `Profile/me.md`, not `Profile/me.md/`

#### Scenario: A patterned kind points at its folder

- **GIVEN** a kind whose file pattern is `Projects/{id}-{slug}/README.md`
- **WHEN** `intro` lists it
- **THEN** its location is `Projects/`

### Requirement: intro says who the owner is, or why it cannot

The `user` section SHALL carry `status`, one of:

- `ok`: the profile kernel exists; the section carries its `ref` (`profile/me`), `name` (its
  title), `aliases`, and its body (the regenerated overlay's when that is real), as `text`;
- `fallback`: no kernel, and exactly one person tagged `self`; the section carries that
  person's `ref` and title only, never its other fields or body;
- `missing`: neither.

When the status is not `ok`, the section SHALL carry `fix`, naming the
`entity_create(type="profile", id="me", ...)` call and saying to ask the owner first. Absent
values SHALL be left out of the section, not sent as null.

#### Scenario: the profile kernel answers

- **GIVEN** a profile `me` titled "Robin Vale" with alias "Robin" and a body
- **WHEN** the `user` section is built
- **THEN** its status is `ok`, `ref` is `profile/me`, `name` is "Robin Vale", `aliases` is `["Robin"]`, and it has no `fix`

#### Scenario: a self-tagged person is shown by ref and title only

- **GIVEN** no profile and person `17` "Sable Northwind" tagged `self`, whose body holds a private note
- **WHEN** the `user` section is built
- **THEN** its status is `fallback`, `person` is `{ref: person/17, title: Sable Northwind}`, it has no `text` or `aliases`, and the private note appears nowhere in it
- **AND** its `fix` names `entity_create`

#### Scenario: no owner says so

- **GIVEN** no profile and no person tagged `self`
- **WHEN** the `user` section is built
- **THEN** its status is `missing` and its `fix` names `entity_create(type="profile", id="me"`

### Requirement: intro's recent entities follow the server's updated stamp

`memory.recent` SHALL list file-backed entities newest first by the graph's `updated` stamp,
missing stamps last, ties by uri, each row carrying its `updated`. It SHALL NOT use file
modification times. Derived inline nodes SHALL be neither listed nor counted in
`recent_total`.

#### Scenario: recent ignores file mtime

- **GIVEN** projects `1`, `2` and `3` stamped `updated` 2026-03-01, 2026-09-01 and 2026-06-01
- **WHEN** `memory.recent` is built
- **THEN** it lists `2`, `3`, `1`, and the first row's `updated` is `2026-09-01T00:00:00Z`

#### Scenario: inline items are not recent entities

- **GIVEN** a person with an inline `employment` item
- **WHEN** `memory.recent` is built
- **THEN** no row is the employment item and `recent_total` excludes it

### Requirement: The intro menu carries each kind's count

Each `ontology` row SHALL carry `count`, the kind's number of entities, from the same
enumeration as the menu. An inline kind SHALL NOT be a row; it SHALL be counted under its
owner as `items` (`{field, kind, count}`), left out when there are none. Every registered
file kind SHALL keep its row, and the result SHALL name the kinds with no entity in `empty`.

#### Scenario: menu rows carry counts and zero kinds are listed as empty

- **GIVEN** one project, one company, and one person with one `employment` item
- **WHEN** the menu is built
- **THEN** `project` and `person` have `count` 1, `employment` is not a row, `person.items` is `[{field: employment, kind: employment, count: 1}]`
- **AND** `profile` is in `empty`
