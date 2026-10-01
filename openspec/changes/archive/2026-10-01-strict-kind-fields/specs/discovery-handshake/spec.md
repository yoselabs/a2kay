## MODIFIED Requirements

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
