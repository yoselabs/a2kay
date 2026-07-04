## ADDED Requirements

### Requirement: Canonical link anchor is kind/id

The system SHALL treat a wikilink of the form `[[kind/id|name]]` as the canonical, unambiguous link, where `kind/id` is the tail of the target's `kay://entity/{kind}/{id}` URI (the anchor) and `name` is optional display text. The resolver SHALL bind such a link to exactly the node `kay://entity/{kind}/{id}` when it exists, independent of any other node's id or title. A `kind/id` anchor whose kind is registered and whose node exists MUST resolve to that node and no other.

#### Scenario: kind/id anchor binds unambiguously

- **GIVEN** both a project `152` and a research `152` exist
- **WHEN** a body contains `[[research/152|R152 substrate]]`
- **THEN** the link resolves to `kay://entity/research/152` (not the project)

#### Scenario: Display name does not affect resolution

- **GIVEN** research `152` has title "Something else"
- **WHEN** a link `[[research/152|Stale Name]]` is resolved
- **THEN** it still binds to `kay://entity/research/152` (the anchor decides, not the name)

### Requirement: Bare id resolves only while globally unambiguous

The system SHALL continue to accept a bare `[[id|name]]` (or `[[title|name]]`) link, resolving it only when exactly one node matches. When more than one node matches (an id that collides across kinds, e.g. `152`), the link MUST remain a **pending** edge and MUST NOT be auto-bound to any candidate. Bare-id links are never silently mis-resolved.

#### Scenario: Ambiguous bare id stays pending

- **GIVEN** both a project `152` and a research `152` exist
- **WHEN** a body contains `[[152]]`
- **THEN** the edge is recorded as pending (unresolved), not bound to either node

#### Scenario: Unambiguous bare id still resolves

- **GIVEN** exactly one node has id `199`
- **WHEN** a body contains `[[199]]`
- **THEN** the link resolves to that node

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
