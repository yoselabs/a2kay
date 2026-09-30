## MODIFIED Requirements

### Requirement: statement is a core inline kind

The system SHALL ship `statement` as a core kind (`storage: inline`, `key: content`) with fields
`id` (string), `content` (string, required), `link` (`link[any]`), `evidence`
(`list[link[any]]`), `rejected_evidence` (`list[link[any]]`) and `attributed_to` (`link[any]`).
A vault MAY override it and SHALL NOT delete it.

#### Scenario: Every vault has statement

- **GIVEN** a vault installed with `pack="none"`
- **WHEN** the ontology loads
- **THEN** `statement` is an inline kind
- **AND** it declares `rejected_evidence` as a list of links
