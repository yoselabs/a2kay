## MODIFIED Requirements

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
