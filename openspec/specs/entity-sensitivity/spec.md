# entity-sensitivity Specification

## Purpose
Keep private and restricted material out of an agent's context unless the user asked: marks on
entities, kinds and fields, inherited through containment; a required visibility in the read
model; deny by default on every agent surface; an opt-in that the owner approves for restricted.

## Requirements

### Requirement: An entity, a kind and a field can be marked sensitive

Every kind SHALL inherit a base field `sensitivity` whose values are `private` and
`restricted`; an entity that leaves it out is normal. A kind MAY declare `sensitivity:` as the
default for its entities, and a field declaration MAY declare `sensitivity:` to withhold that
field's value. Levels SHALL order `normal < private < restricted`.

#### Scenario: The base field is accepted on any kind

- **WHEN** a decision is created with `fields: {sensitivity: private}`
- **THEN** the write is accepted with no `undeclared_field` finding

#### Scenario: An unknown level is refused

- **WHEN** an entity is written with `sensitivity: secret`
- **THEN** the write is refused naming `private` and `restricted` as the allowed values

### Requirement: Sensitivity is inherited through containment only

The effective level of an entity SHALL be the highest of its own mark, its kind's default and
its parent's effective level; an inline item SHALL take its owner's. A link SHALL NOT carry a
level. The graph and the search index SHALL store the effective level and re-derive it on
every index pass, when a mark changes and when an entity moves to another parent.

#### Scenario: A child of a restricted container is restricted

- **GIVEN** a project marked `restricted` holding a register with no mark of its own
- **WHEN** the vault is indexed
- **THEN** the register's effective level is `restricted` in the graph and on its chunks

#### Scenario: A linked entity stays normal

- **GIVEN** a restricted research whose body links a normal source
- **WHEN** the vault is indexed
- **THEN** the source's effective level is normal

#### Scenario: Re-marking a container re-derives its subtree

- **GIVEN** a normal project with a decision inside it
- **WHEN** the project is updated with `sensitivity: private`
- **THEN** the decision's effective level is `private` in the graph and on its search chunks

#### Scenario: Moving out of a sensitive container lowers the level

- **GIVEN** a decision inside a private project
- **WHEN** the CLI moves it under a normal project
- **THEN** its effective level is normal

### Requirement: The read model takes a required visibility

Every agent-facing read of the graph and the search index SHALL take a `Visibility` argument
that has no default, and SHALL return nothing above its ceiling. The search index SHALL apply
the ceiling in SQL before ranking and before any top-k cut.

#### Scenario: Sensitive chunks do not crowd out normal hits

- **GIVEN** forty restricted entities whose text dominates a term and three normal ones that
  contain it
- **WHEN** an agent asks `find(text=<term>)`
- **THEN** the three normal entities are returned
- **AND** no restricted entity is

### Requirement: Agent surfaces deny sensitive content by default

Without an opt-in, an MCP or UI call SHALL NOT receive the title, fields, body, snippet or
count of a private or restricted entity from any tool or resource:

- `find` SHALL omit them and report `withheld`: the number of private matches left out; it
  SHALL never count restricted ones;
- `read` of a private entity SHALL refuse `private_withheld`, of a restricted one
  `restricted`, each with a hint naming the opt-in;
- `find` whose `parent`, `backlinks_of` or `outgoing_of` names a withheld entity SHALL refuse
  the same way;
- a link, a related row or an ancestor whose target is withheld SHALL be `{ref, sensitivity}`
  with no title;
- in a read body, a wikilink bound to a withheld target SHALL read `[[type/id]]`;
- a field declared sensitive SHALL be omitted from a read and named in `withheld_fields`, and
  SHALL be refused as a `find` filter, order or facet, and left out of a row's summary;
- `intro` counts, recent rows and the owner fallback SHALL leave them out; its stats SHALL
  count them by level;
- the entity, browse, index and intro resources SHALL leave them out or refuse them;
- error payloads (`version_conflict.current`, `ambiguous_ref` candidates, unresolved mention
  candidates) SHALL obey the same visibility.

The CLI SHALL see everything.

#### Scenario: Listing registers leaves the restricted ones out

- **GIVEN** a restricted project holding two registers, and normal registers elsewhere
- **WHEN** an agent calls `find(type="register")`
- **THEN** only the normal registers come back and the response carries no `withheld`

#### Scenario: A private match is counted, not shown

- **GIVEN** a private decision titled with a word a normal decision also holds
- **WHEN** an agent calls `find(text=<word>)`
- **THEN** only the normal decision is a row
- **AND** `withheld` is 1

#### Scenario: Reading a restricted ref refuses with a hint

- **WHEN** an agent calls `read(ref=<a restricted entity>)`
- **THEN** the call fails with code `restricted` and a hint naming `sensitive`
- **AND** the error carries no title, field or body of the entity

#### Scenario: A link to a restricted entity is a stub, its body text masked

- **GIVEN** a normal note whose body says `[[project/99|Wellness log]]` and whose `about`
  links a restricted source
- **WHEN** an agent reads the note
- **THEN** the link rows to both targets carry `ref` and `sensitivity` and no title
- **AND** the body reads `[[project/99]]`

#### Scenario: A sensitive field is withheld from a visible entity

- **GIVEN** a kind whose `relationship` field is declared `sensitivity: private`
- **WHEN** an agent reads an entity of it
- **THEN** `relationship` is not among the fields and `withheld_fields` names it

#### Scenario: A sensitive field is no filter

- **GIVEN** a kind whose `mood` field is declared `sensitivity: private` and named in its summary
- **WHEN** an agent calls `find(type=…, where={mood: …})`, or facets or orders by `mood`
- **THEN** the call fails `private_withheld` naming the field
- **AND** a plain `find(type=…)` lists the entities with no `mood` in their summary

#### Scenario: Intro leaves the sensitive set out

- **GIVEN** restricted sources that are the newest entities of the vault
- **WHEN** an agent calls `intro`
- **THEN** no count, recent row or title in the manifest names them

#### Scenario: No tool or resource leaks a canary

- **GIVEN** a vault whose private and restricted entities, and a restricted field of a normal
  person, each carry a unique canary string
- **WHEN** every MCP tool and resource is called without an opt-in, including a call that
  provokes a version conflict on a restricted entity
- **THEN** no response contains a canary

### Requirement: An agent may opt in, and restricted asks the owner

`find` and `read` SHALL take `sensitive: {level, reason}`. With `level: private` the call SHALL
see private content and the audit line SHALL record the reason with `consent: agent`. With
`level: restricted` the server SHALL ask the owner through MCP elicitation, quoting the
reason, before it answers: on approval the call sees restricted content with
`consent: user`; on a refusal or a cancel it SHALL fail `consent_declined`; when the client
did not declare elicitation, or the call has no MCP session, it SHALL fail
`consent_unavailable`. Every sensitive row and entity returned SHALL carry its `sensitivity`.

#### Scenario: A private opt-in reads a private entity

- **WHEN** an agent calls `read(ref=<private>, sensitive={level: private, reason: "user asked"})`
- **THEN** the entity is returned with `sensitivity: private`
- **AND** the audit line records `consent: agent` and the ref in `exposed`

#### Scenario: The owner approves a restricted read

- **GIVEN** a client that answers elicitation with `approve`
- **WHEN** an agent calls `find(parent=<restricted project>, sensitive={level: restricted, reason: "lab results"})`
- **THEN** the elicitation message quotes the reason
- **AND** the restricted entities are returned, each with `sensitivity: restricted`

#### Scenario: The owner declines

- **GIVEN** a client that answers elicitation with `deny`
- **WHEN** an agent asks for restricted content
- **THEN** the call fails `consent_declined`

#### Scenario: The client cannot elicit

- **GIVEN** a client that did not declare the elicitation capability
- **WHEN** an agent asks for restricted content
- **THEN** the call fails `consent_unavailable` and no elicitation is sent

### Requirement: Jobs see normal content only

A job SHALL read at the normal ceiling whether it runs over the spoke or in process, and SHALL
NOT be able to raise it.

#### Scenario: An in-process job does not see a private entity

- **GIVEN** a private decision
- **WHEN** a job driven in process lists decisions
- **THEN** the private decision is not among them

### Requirement: Lowering a mark is refused over MCP

An `update` from any principal but the CLI SHALL refuse with `sensitivity_lower` when it
lowers or unsets the entity's own mark, or moves it under a parent that lowers its effective
level, unless its own mark keeps it as high. Raising SHALL always be allowed.

#### Scenario: An agent cannot unmark an entity

- **GIVEN** an entity marked `restricted`
- **WHEN** an agent updates it with `fields: {sensitivity: null}` and `force: true`
- **THEN** the call fails `sensitivity_lower` and the file is unchanged

#### Scenario: An agent may raise a mark

- **WHEN** an agent updates a normal entity with `fields: {sensitivity: private}`
- **THEN** the write is accepted

### Requirement: A count describes only what the caller can see

Every count an agent receives SHALL be computed over the same visible set as the rows it
describes. A count SHALL NOT include an entity the caller's visibility withholds, except the
explicit `withheld` and `sensitive` fields, which count private matches and withheld entities
by level as their own names say:

- `read.link_counts` SHALL count only the children and links the caller can see, so its
  children count equals `find(parent=…, transitive=False).total` and the row's `children`;
- `intro.stats.broken_refs` SHALL count the broken links the same caller's `graph.broken_refs`
  lists, which leaves out links written by withheld entities;
- `intro.stats.nodes_total` plus the sum of `intro.stats.sensitive` SHALL equal the CLI's
  `nodes_total`.

#### Scenario: A withheld child is not counted by read

- **GIVEN** a normal project with two normal decisions and one restricted decision under it
- **WHEN** an agent calls `read(ref=<the project>)`
- **THEN** `link_counts` counts 2 children
- **AND** `find(parent=<the project>, transitive=False).total` is 2 and the project's row says `children: 2`

#### Scenario: A broken link written by a restricted entity is not counted

- **GIVEN** a restricted note and a normal note, each with one broken wikilink
- **WHEN** an agent calls `intro(sections=["stats"])`, and `graph.broken_refs` lists under the same principal
- **THEN** `stats.broken_refs` is 1 and the listing has 1 row
- **AND** the CLI counts and lists 2

#### Scenario: The stats partition the entities

- **GIVEN** a normal company and a private person holding one inline employment item
- **WHEN** the CLI and an agent each call `intro(sections=["stats"])`
- **THEN** the CLI's `nodes_total` is 2
- **AND** the agent's `nodes_total` is 1 and its `sensitive` is `{private: 1}`
