## ADDED Requirements

### Requirement: A whole-vault index drops the nodes of files that are gone

An index walk over the whole vault SHALL delete every node that has a file path and was not met by the walk — its file deleted, unreadable, or now answering to another address — together with its outgoing edges and derived nodes, and every derived (inline-item) node whose owner is gone or whose owner's kind no longer declares inline items, before links are bound. A link to such a node SHALL then be pending and reported as a broken ref. A walk scoped to named paths SHALL NOT delete nodes it did not name.

#### Scenario: A deleted entity's link shows broken after reindex
- **GIVEN** entity B linking `[[research/alpha]]`, and research `alpha`'s file deleted outside a2kay
- **WHEN** `admin reindex` runs
- **THEN** the graph holds no node for `research/alpha` and `graph doctor` reports B's link as broken

#### Scenario: Items a kind stopped declaring are dropped
- **GIVEN** a derived `statement` node owned by a research, and research declares no inline items
- **WHEN** `admin reindex` runs
- **THEN** the graph holds no node for that statement

#### Scenario: Live nodes survive
- **GIVEN** a vault whose files are all present
- **WHEN** `admin reindex` runs
- **THEN** the graph holds the same nodes as before
