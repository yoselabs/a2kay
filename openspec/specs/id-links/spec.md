# id-links Specification

## Purpose
How a wikilink binds to an entity. The canonical anchor is `[[type/id|name]]` — the tail of the target's `kay://entity/{type}/{id}` URI — which resolves to exactly that node regardless of what else shares its id or title. A bare id resolves only while it stays globally unambiguous, numeric ids are padding-insensitive while non-numeric ids are exact, display names resync by scan, and links inside code spans are not links at all.

## Requirements

### Requirement: Canonical link anchor is type/id

The system SHALL treat a wikilink of the form `[[type/id|name]]` as the canonical, unambiguous link, where `type/id` is the tail of the target's `kay://entity/{type}/{id}` URI (the anchor) and `name` is optional display text. The resolver SHALL bind such a link to exactly the node `kay://entity/{type}/{id}` when it exists, independent of any other node's id or title. A `type/id` anchor whose type is registered and whose node exists MUST resolve to that node and no other.

#### Scenario: type/id anchor binds unambiguously

- **GIVEN** both a project `152` and a research `152` exist
- **WHEN** a body contains `[[research/152|R152 substrate]]`
- **THEN** the link resolves to `kay://entity/research/152` (not the project)

#### Scenario: Display name does not affect resolution

- **GIVEN** research `152` has title "Something else"
- **WHEN** a link `[[research/152|Stale Name]]` is resolved
- **THEN** it still binds to `kay://entity/research/152` (the anchor decides, not the name)

### Requirement: Numeric ids are padding-insensitive; non-numeric ids are exact

The system SHALL treat an all-digit id as a padding-insensitive integer: an id and a link anchor are canonicalized to the unpadded integer form (`085` and `85` are the **same** identity), so both `[[85]]` and `[[085]]`, and both `[[project/85]]` and `[[project/085]]`, resolve to the one node. A non-numeric id (a slug such as `morgan`, or a letter-prefixed id such as `P095`) is matched **exactly** — it is a distinct identity, not equated to any bare number. This canonicalization applies uniformly to node identity, anchor resolution, bare-id resolution, and the id-mismatch check.

An entity address SHALL canonicalize its id when it is constructed, and SHALL refuse a type or id outside the `kay://` grammar at construction. No code path SHALL be able to hold an address whose numeric id is padded.

#### Scenario: Zero-padded link resolves to unpadded node

- **GIVEN** exactly one node whose canonical id is `85` (folder `Projects/085-x`)
- **WHEN** a body contains `[[085]]` (or `[[project/085]]`)
- **THEN** the link resolves to that node

#### Scenario: Slug id is matched exactly

- **GIVEN** a person node with id `morgan`
- **WHEN** a body contains `[[morgan]]`
- **THEN** it resolves to that node, and no numeric canonicalization is applied

#### Scenario: A padded id cannot be held as an address

- **GIVEN** a caller naming project `085`
- **WHEN** the address is constructed
- **THEN** it names `kay://entity/project/85`, and every verb given `085` answers as it does for `85`

#### Scenario: A malformed address is refused where it is built

- **GIVEN** a type `Project` or an id containing a slash
- **WHEN** an address is constructed from it
- **THEN** construction fails with a URI error, before any lookup runs

### Requirement: Bare id resolves only while globally unambiguous

The system SHALL continue to accept a bare `[[id|name]]` (or `[[title|name]]`) link, resolving it against any of the node's resolution keys — its canonical numeric `id`, its `title`, its `legal_name`, or any of its `aliases` — and binding only when exactly one node matches. When more than one node matches (an id that collides across types, e.g. `152`, or an alias shared by two entities), the link MUST remain a **pending** edge and MUST NOT be auto-bound to any candidate. Bare links are never silently mis-resolved.

#### Scenario: Ambiguous bare id stays pending

- **GIVEN** both a project `152` and a research `152` exist
- **WHEN** a body contains `[[152]]`
- **THEN** the edge is recorded as pending (unresolved), not bound to either node

#### Scenario: Unambiguous bare id still resolves

- **GIVEN** exactly one node has id `199`
- **WHEN** a body contains `[[199]]`
- **THEN** the link resolves to that node

#### Scenario: Alias resolves to its entity

- **GIVEN** a company node with id `059`, title `Acme`, and `aliases: ["Acme Co"]`
- **WHEN** a body contains `[[Acme Co]]`
- **THEN** the link resolves to the `059` node

#### Scenario: Legal name resolves to its entity

- **GIVEN** a company node with title `Contoso` and `legal_name: "Contoso Holdings LLP"`
- **WHEN** a body contains `[[Contoso Holdings LLP]]`
- **THEN** the link resolves to that node

#### Scenario: Ambiguous alias stays pending

- **GIVEN** two distinct nodes each carry the alias `Acme`
- **WHEN** a body contains `[[Acme]]`
- **THEN** the edge is recorded as pending, not bound to either node

### Requirement: Display-name resync scan

The system SHALL provide a maintenance operation that scans wikilinks and, for each `[[anchor|name]]` whose resolved target's current title differs from `name`, rewrites the display `name` to the current title — leaving the `anchor` and link integrity untouched. The scan is idempotent, reports the number of links updated, and never runs on the write path (a stale display name is not a broken link).

#### Scenario: Resync updates stale display text only

- **GIVEN** a link `[[research/152|Old Title]]` whose target's current title is "New Title"
- **WHEN** the resync scan runs
- **THEN** the link becomes `[[research/152|New Title]]`
- **AND** the anchor `research/152` is unchanged and the edge still resolves to the same node

#### Scenario: Resync is idempotent

- **WHEN** the resync scan runs twice over a vault whose display names already match
- **THEN** the second run updates zero links

### Requirement: Code-span wikilinks are excluded from body link extraction

A `[[wikilink]]` occurring inside a code span — an inline code span (`` `…` ``) or a fenced code
block (```` ``` ```` or `~~~`) — SHALL NOT be extracted as a link. It is a syntax example, not a
reference, so it produces no edge, no pending ref, and no broken-ref finding. Body link extraction
is shared by the graph indexer (edge extraction) and the validation service (ref checks) through a
single code-span-aware scan, so both agree. Wikilinks outside code spans are extracted exactly as
before; frontmatter relation values are unaffected (frontmatter is not markdown-rendered).

#### Scenario: An inline-code wikilink is not a link

- **GIVEN** an entity body containing the text ``the convention is `[[me]]` / `[[Me]]` `` and no
  entity resolving to `me`
- **WHEN** the vault is indexed and `graph.broken_refs()` / `graph.validate_vault()` run
- **THEN** no edge, no pending ref, and no broken-ref finding is produced for `[[me]]` or `[[Me]]`

#### Scenario: A fenced-code wikilink is not a link

- **GIVEN** a body with a fenced block containing `[[example]]` and a real `[[project/136]]` in prose
  outside the block, where `project/136` exists
- **WHEN** the vault is indexed
- **THEN** an edge is created for `[[project/136]]` and none for `[[example]]`

#### Scenario: A real wikilink next to a code example still resolves

- **GIVEN** a body ``rewrites every `[[link]]` when renaming [[person/56]]`` where `person/56` exists
- **WHEN** the vault is indexed
- **THEN** a link edge to `person/56` is created and the code-span `[[link]]` is ignored
