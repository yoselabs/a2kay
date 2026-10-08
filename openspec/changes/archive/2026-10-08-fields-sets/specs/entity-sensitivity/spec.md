## MODIFIED Requirements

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
