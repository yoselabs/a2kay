# id-links Specification

## Purpose
TBD - created by archiving change id-link-format. Update Purpose after archive.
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

#### Scenario: Zero-padded link resolves to unpadded node

- **GIVEN** exactly one node whose canonical id is `85` (folder `Projects/085-x`, frontmatter `id: 85`)
- **WHEN** a body contains `[[085]]` (or `[[project/085]]`)
- **THEN** the link resolves to that node

#### Scenario: Slug id is matched exactly

- **GIVEN** a person node with id `morgan`
- **WHEN** a body contains `[[morgan]]`
- **THEN** it resolves to that node, and no numeric canonicalization is applied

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

