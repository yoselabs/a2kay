## ADDED Requirements

### Requirement: Update merges inline items by their key

When `update` receives a list for a field of type `list[<inline kind>]`, the system SHALL merge it
into the stored list item by item, matching on the item's `id`, else its key field. A matched item
SHALL have the sent fields replaced and its other fields kept; an unmatched item SHALL be appended;
stored items not sent SHALL be unchanged; an item sent with `"$delete": true` SHALL be removed.

#### Scenario: One statement changes, its siblings stay

- **GIVEN** a person with three statements
- **WHEN** `update` sends `statements: [{content: "Robin works at Acme", rejected_evidence: ["[[source/12]]"]}]`
- **THEN** that statement gains `rejected_evidence`
- **AND** the other two statements are unchanged

#### Scenario: An item is removed by key

- **WHEN** `update` sends `statements: [{content: "Robin works at Acme", "$delete": true}]`
- **THEN** that statement is gone and the others remain
