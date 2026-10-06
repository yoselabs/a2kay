## ADDED Requirements

### Requirement: a filter narrows the answer and never empties it by accident

A `where` entry on a link field SHALL name an entity, by ref or by name, resolved as an addressing
argument is: a value naming no entity SHALL be refused with `not_found`, and the entry SHALL match
the entities whose field links that entity (`!=`: those whose field does not). Only `=` and `!=`
SHALL apply to a link field. When `find` ranks a related tier under filters, every leg SHALL rank
within the entities the filters admit, before it takes its top candidates.

#### Scenario: a link field is filtered by the entity it names

- **GIVEN** a call whose `people` links `person/1` "Robin Vale"
- **WHEN** `find(type="call", where={"people": "person/1"})` or `where={"people": "Robin Vale"}` is called
- **THEN** the call is returned and counted

#### Scenario: a link filter naming no entity is refused

- **WHEN** `find(type="call", where={"people": "person/999"})` is called and no such entity exists
- **THEN** the call fails with `not_found`

#### Scenario: the related tier ranks inside the filters

- **GIVEN** many captures that match a question better than the one decision that also matches it
- **WHEN** `find(text=<the question>, type="decision")` is called
- **THEN** the decision is returned as a related row
