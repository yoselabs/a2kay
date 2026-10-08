# discovery-handshake Specification

## Purpose
The `intro` verb on the MetaRouter — how an agent that has just connected learns what this vault is, what types it has, and what it should do next. The manifest is IMA-style and multi-module, enforcing progressive-disclosure token tiers so the first tier stays inside a bounded budget and deeper detail is fetched only when asked for. It degrades gracefully when a source is missing or a stub, carries nothing about git (history is the server's), and is self-orienting through its own tool description, so a cold agent needs no out-of-band instructions.

## Requirements

### Requirement: MetaRouter exposes a discovery `intro` verb

The system SHALL expose a top-level `MetaRouter` (slug `meta`) alongside the foundation
routers. It SHALL provide one read verb, `intro`, with the signature
`intro(kind: str | None = None, sections: list[str] | None = None, detail: bool = False)`,
exposed as the MCP tool `intro` and the CLI command `a2kay meta intro`. A name in `sections`
that is not a section SHALL fail `invalid_argument` with `details.argument == "sections"` and
`details.allowed` listing the sections, never be ignored. The MetaRouter MUST NOT exceed the
≤6 top-level router cap.

#### Scenario: intro is registered and callable on all surfaces

- **WHEN** the app is built
- **THEN** the MCP tool list contains `intro`
- **AND** `a2kay meta intro` resolves on the CLI

#### Scenario: intro returns a typed manifest, not a loose dict

- **WHEN** `intro` is called with default arguments
- **THEN** it returns a Pydantic response model (an `IntroResult`) whose fields
  are the requested sections
- **AND** the result validates against the declared response model

#### Scenario: an unknown section is refused

- **WHEN** `intro(sections=["types"])` is called
- **THEN** it fails `invalid_argument` with `details.argument == "sections"` and `details.allowed` including `ontology` and `map`

### Requirement: intro enforces progressive-disclosure token tiers

`intro` SHALL bound its output by tier. At L0 (`detail=False`, the default) the
manifest SHALL target ≈400 tokens: per-section entity lists MUST be truncated to
at most five, and prose sources MUST be summarized or
head-truncated rather than dumped whole. At L1 (`detail=True`) the manifest MAY
expand to ≈1.5K tokens with fuller section bodies. Deeper detail (L2+) SHALL be
obtained through follow-up CRUD/graph verbs, not through `intro`.

#### Scenario: L0 truncates entity lists

- **WHEN** a section has more than five candidate entities
- **AND** `intro` is called with `detail=False`
- **THEN** that section lists at most five entities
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

Discovery MUST NOT depend on any client honoring the advisory MCP `server.instructions` field.
The `intro` tool SHALL carry a concise, self-orienting description that tells a cold agent this
is the call to make first to learn who the owner is, the knowledge base's kinds, what is live
and new, and the one call for common questions, and that `intro(kind=…)` returns one kind's
structure. The description SHALL NOT mention files, paths, folders, frontmatter or ID/path
conventions.

#### Scenario: intro advertises itself as the orientation entry point

- **WHEN** the `intro` tool's description is inspected
- **THEN** it states that calling `intro` first orients the agent
- **AND** it names what it returns (owner, kinds, what is live and new, routes) and `intro(kind=…)`
- **AND** it contains none of the words `path`, `file`, `folder`, `frontmatter`

#### Scenario: discovery does not require server.instructions

- **WHEN** the MCP server is built without any `server.instructions` value
- **THEN** `intro` is still listed in the flat tool catalog and callable
- **AND** orientation is fully available through calling `intro`

### Requirement: a2kay populates the MCP server-instructions connect-time pitch

a2kay SHALL populate the MCP server's advisory `instructions` field with a concise connect-time
pitch that names the owner, advises an agent to call `intro` first to learn the knowledge base's
kinds, how to address an entity (`type/id`) and the one call for common questions, and to report
friction with the `feedback` tool when a tool or response is unhandy, confusing, or missing.

The owner line SHALL come from the profile kernel only: its title, and its `role` and
`employer` (the employer's title) when the kernel carries them — never `legal_name` or the
kernel's body. Without a kernel, the line SHALL say there is no owner profile yet and that
`intro` explains how to add one. The pitch SHALL be computed deterministically, with no LLM
call, when a session initializes, or at server start where the transport cannot recompute it
per session. It SHALL be at most 600 characters. It SHALL NOT teach file, path or ID/path
conventions, and SHALL NOT be read from `.a2kay/prompt.md`.

This nudge SHALL be best-effort and additive: an agent reaching `intro` through the flat tool
catalog and its self-orienting description remains fully sufficient.

The environment SHALL win over a2kay's default: when `A2KAY_MCP_INSTRUCTIONS` is set, that value
SHALL be used; a2kay SHALL supply its default pitch only when it is unset.

#### Scenario: the built app advertises the connect-time pitch by default

- **GIVEN** a profile kernel titled "Robin Vale" with `role` "Engineer", employer company "Acme", and a `legal_name`
- **WHEN** the MCP server is built without an `A2KAY_MCP_INSTRUCTIONS` environment override and a session initializes
- **THEN** its `instructions` value names "Robin Vale", "Engineer" and "Acme" and not the legal name
- **AND** it advises the agent to call `intro` first and to report friction with `feedback`
- **AND** it does not contain the words `path` or `ID and path conventions`
- **AND** it is at most 600 characters

#### Scenario: no kernel says so

- **GIVEN** a vault with no profile kernel
- **WHEN** a session initializes
- **THEN** the `instructions` say there is no owner profile yet and name `intro`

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
paired with its `when_to_use` trigger and its count ("The intro menu carries each kind's
count"). This is a prescriptive routing aid — it tells the agent *when* to reach for a type —
and deliberately carries neither per-type field detail (that is `intro(kind=…)`) nor where the
type's files live.

Structural write-time detail — a type's `shape` and its `composition` cardinalities (read from
the type's `children:`) — SHALL be omitted at L0 and returned at L1 (`detail=True`).

The menu reflects the currently registered types, so a vault that adds or overrides a type sees
it here.

#### Scenario: intro lists each type with its trigger

- **WHEN** `intro` is invoked on a fresh instance
- **THEN** its output includes each shipped type paired with that type's `when_to_use` trigger
- **AND** it includes no per-type field schema and no location

#### Scenario: structural detail is L1-only

- **WHEN** `intro` is invoked without `detail`
- **THEN** no type entry carries `shape` or `composition`
- **WHEN** `intro` is invoked with `detail=True`
- **THEN** every type entry carries them

### Requirement: The L0 manifest stays inside a bounded budget

The default (L0) `intro` manifest SHALL serialize below a fixed char ceiling, and the
registered-type menu SHALL account for less than 60% of it. `map` is paid for by what this
change removes (`memory`, `stats.per_type`, `where_to_look`, per-kind locations). The `intro`
tool SHALL publish no output schema (mcp-surface), so the manifest's shape costs the tool list
nothing.

#### Scenario: the default manifest fits the budget

- **GIVEN** a vault with the shipped ontology and entities present
- **WHEN** `intro` is called with no arguments
- **THEN** the serialized result is below the ceiling
- **AND** the `ontology` section is less than 60% of it

### Requirement: intro shows open asks

`meta.intro` SHALL offer an `asks` section: the number of open asks at L0, and at L1 (`detail=True`)
the asks themselves (id, question, about, asked_by), oldest first, capped at
five with shown-versus-total. It SHALL report zero when none are open. The
`inbox` and `verification` sections SHALL NOT exist.

#### Scenario: intro counts open asks

- **GIVEN** three open asks
- **WHEN** `meta.intro` is called without `detail`
- **THEN** the `asks` section reports a total of three and lists none

#### Scenario: intro lists open asks at L1

- **GIVEN** three open asks and one answered ask
- **WHEN** `meta.intro(detail=True)` is called
- **THEN** the `asks` section lists the three open asks

### Requirement: intro says who the owner is, or why it cannot

The `user` section SHALL carry `status`, one of:

- `ok`: the profile kernel exists; the section carries its `ref` (`profile/me`), `name` (its
  title), `aliases`, and its body (the regenerated overlay's when that is real), as `text`;
- `fallback`: no kernel, and exactly one person tagged `self`; the section carries that
  person's `ref` and title only, never its other fields or body;
- `missing`: neither.

When the status is not `ok`, the section SHALL carry `fix`, naming the
`create(type="profile", id="me", …)` call and saying to ask the owner first. Absent values
SHALL be left out of the section, not sent as null. The section SHALL NOT carry a file name.

#### Scenario: the profile kernel answers

- **GIVEN** a profile `me` titled "Robin Vale" with alias "Robin" and a body
- **WHEN** the `user` section is built
- **THEN** its status is `ok`, `ref` is `profile/me`, `name` is "Robin Vale", `aliases` is `["Robin"]`, and it has no `fix`

#### Scenario: a self-tagged person is shown by ref and title only

- **GIVEN** no profile and person `17` "Sable Northwind" tagged `self`, whose body holds a private note
- **WHEN** the `user` section is built
- **THEN** its status is `fallback`, `person` is `{ref: person/17, title: Sable Northwind}`, it has no `text` or `aliases`, and the private note appears nowhere in it
- **AND** its `fix` names `create`

#### Scenario: no owner says so

- **GIVEN** no profile and no person tagged `self`
- **WHEN** the `user` section is built
- **THEN** its status is `missing` and its `fix` names `create(type="profile", id="me"`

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

### Requirement: intro assembles a multi-module manifest of entities, not files

`intro` SHALL assemble its result from existing sources only — it MUST NOT introduce new
persisted state. The section taxonomy SHALL be: `copilot` (from `.a2kay/prompt.md`), `user`
(from the profile kernel plus its distilled overlay when present), `map` (the vault's shape and
routes, computed from the graph), `skills` (the `.a2kay/skills/` index), `ontology` (each
registered kind as a routing line with its count) with `empty`, `stats` (`nodes_total`,
`broken_refs` and `unindexed_files`), `constitution` (the ingestion constitution's `global`
rules plus the list of its non-`global` scope headings), and `asks`.

There SHALL be no `where_to_look`, `memory`, `inbox` or `verification` section, and `stats`
SHALL carry no per-kind counts (the menu's `count` is the one enumeration). No section SHALL
carry a vault path: rows name entities by `ref` and `title`.

`stats.nodes_total` SHALL count the entities the caller can see; an inline item SHALL count
with its owner, not on its own, as it does in `stats.sensitive`. `stats.broken_refs` SHALL
count the broken links written by entities the caller can see.

`stats.unindexed_files` SHALL count markdown files in the vault that are not entities (not
indexed as a graph node and not an overlay, feedback record or `.a2kay/` file), so an agent can
tell the owner that content exists which `find` cannot reach.

When `sections` is provided, only the named sections SHALL be assembled. When
`.a2kay/constitution.md` is absent, the `constitution` section SHALL be null.

`intro` SHALL NOT include a git, sync or history element: history is server-owned and its
health is an operator concern (`server-owned-history`).

#### Scenario: default call returns all sections

- **WHEN** `intro` is called with `sections=None`
- **THEN** the result contains `copilot`, `user`, `map`, `skills`, `ontology`, `stats`, and `constitution`
- **AND** it has no `where_to_look`, `memory`, `inbox` or `verification` member

#### Scenario: section filter narrows the manifest

- **WHEN** `intro` is called with `sections=["ontology", "stats"]`
- **THEN** only `ontology` and `stats` are populated
- **AND** unrequested sections are absent or null

#### Scenario: ontology section lists each registered type once

- **WHEN** the vault has types registered in the ontology store
- **THEN** the `ontology` section contains one entry per file kind
- **AND** each entry carries the type name, its `when_to_use` and its count, and no location

#### Scenario: stats reflect the live graph

- **WHEN** the graph holds N entities (inline items not counted) and B broken references
- **THEN** `stats.nodes_total` is N and `stats.broken_refs` is B
- **AND** `stats` has no per-kind list

#### Scenario: stats count markdown that is no entity

- **GIVEN** a vault with two entities and three markdown files that match no kind
- **WHEN** `intro` is called
- **THEN** `stats.unindexed_files` is 3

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

### Requirement: intro maps the vault from the graph

The `map` section SHALL be computed from the graph on each call, with no LLM, no job and no
persisted state. It SHALL carry:

- `kinds`: the file kinds with at least one entity, most entities first (ties by name), at most
  six at L0 and all at L1, each `{kind, count, live?, recent}`. `live` SHALL be the number of
  the kind's entities whose status is in the class named `live` of its status enum (ontology-
  engine), absent when the kind declares no such class. `recent` SHALL be up to 2 (L0) or 5 (L1)
  `{ref, title, when}`, latest `when` first, ties by ref — the order `find(order="-when")`
  returns. Inline kinds SHALL NOT be listed.
- `routes`: `[{ask, call}]`, one per everyday question a route template covers (owner, what is
  live, what is new, the inbox, the latest of a kind, an old code, a kind's fields), each
  `call` a `find`, `read` or `intro` call written out with its arguments. A route SHALL be
  rendered only when every kind, field and lifecycle class it names exists in this vault.

Every rendered `call` SHALL run (mcp-surface: "A tool description names only tools an agent
can call").

#### Scenario: the map counts and orders by domain time

- **GIVEN** three captures that arrived 2026-07-20, 2026-06-01 and 2026-07-03, all with `created` stamped by one migration, and one project
- **WHEN** `intro()` is called
- **THEN** `map.kinds` lists `capture` with `count` 3 before `project`
- **AND** the capture's `recent` is the 2026-07-20 then the 2026-07-03 capture

#### Scenario: live counts the live class

- **GIVEN** `project.status` declares `classes: {live: [active, blocked], done: [closed]}` and projects `active`, `blocked` and `closed`
- **WHEN** `intro()` is called
- **THEN** the project row's `live` is 2

#### Scenario: a route is rendered only where it applies

- **GIVEN** a vault with captures but no kind named `journal`
- **WHEN** `intro()` is called
- **THEN** a route for the inbox names `find(type="capture"`
- **AND** no route names `journal`

### Requirement: intro(kind) returns one kind's structure

`intro(kind=<name>)` SHALL return that kind alone, instead of the manifest: its `when_to_use`,
`time`, `summary`, every field it has with the whole of its declaration as
`{name, type, required, list?, default?, enum?, classes?, targets?, one_of?, inherited_from?, fields?}`
(`list` true for a list field; `targets` the kinds a link field accepts; `one_of` the field whose
values this one must be among; `inherited_from` the definition a field comes from when the kind
does not declare it itself; an inline kind shown as a field whose `fields` are the inline kind's
own, each defined the same way), and its parent and child kinds, each with its `when_to_use`
and, for a child, its cardinality. No part of a field's declaration SHALL be dropped. An inline kind asked for by name SHALL return its fields and
`inline_in`, the kinds that hold it. An unregistered kind SHALL fail `unknown_type` with the registered set.
The same structure SHALL be what a write refused for its fields carries (self-correcting-errors).

#### Scenario: one kind's fields

- **GIVEN** `capture` with a required `title`, a `status` enum defaulting to `new`, and `time: arrived_at`
- **WHEN** `intro(kind="capture")` is called
- **THEN** it returns `capture`'s `when_to_use`, `time` `arrived_at`, and a `status` field with its enum, default `new` and classes
- **AND** it carries no `user`, `map` or `ontology` section

#### Scenario: an inline kind shows as a field of its owner

- **GIVEN** `person` with an `employment` field of the inline kind `employment`
- **WHEN** `intro(kind="person")` is called
- **THEN** its `employment` field carries `fields` listing the inline kind's fields
- **AND** `intro(kind="employment")` returns the inline kind's fields with `inline_in` `["person"]`

#### Scenario: every part of a field's declaration comes back

- **GIVEN** the `ask` kind, whose `answer` is `one_of` its `options` list and whose `title` comes from the base definition
- **WHEN** `intro(kind="ask")` is called
- **THEN** its `answer` field carries `one_of` `options`, its `options` field carries `list` true, and its `aliases` field carries `inherited_from` `base`

#### Scenario: an unknown kind is refused

- **WHEN** `intro(kind="meeting")` is called and no kind `meeting` is registered
- **THEN** it fails `unknown_type` with `details.registered`

### Requirement: intro stats count inline items apart

`intro.stats` SHALL carry `inline_items`: the items inside entities (a person's employment rows) that
`find` lists as rows of their own kind, when there are any, so that `nodes_total` plus `inline_items`
equals the total of an unfiltered `find`.

#### Scenario: Totals reconcile
- **GIVEN** one company and one person with one employment row
- **WHEN** `intro(sections=["stats"])` and `find(limit=0)` are called
- **THEN** `inline_items` is 1 and `nodes_total + inline_items` equals the find total
