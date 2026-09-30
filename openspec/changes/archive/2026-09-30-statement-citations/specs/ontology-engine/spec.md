## MODIFIED Requirements

### Requirement: statement is a core inline kind

The system SHALL ship `statement` as a core kind (`storage: inline`, `key: content`) with fields
`id` (string), `content` (string, required), `link` (`link[any]`), `evidence`
(`list[link[any]]`), `rejected_evidence` (`list[link[any]]`), `citations` (`list[string]`) and
`attributed_to` (`link[any]`). `citations` holds where a claim came from as text; it is not
evidence and sets no strength. A vault MAY override the kind and SHALL NOT delete it.

#### Scenario: Every vault has statement

- **GIVEN** a vault installed with `pack="none"`
- **WHEN** the ontology loads
- **THEN** `statement` is an inline kind
- **AND** it declares `rejected_evidence` as a list of links and `citations` as a list of strings

#### Scenario: A citation is text, not evidence

- **GIVEN** a statement with `citations: ["Homebrew Taps Documentation — https://docs.brew.sh/Taps"]` and no `evidence`
- **WHEN** it is validated and indexed
- **THEN** it has no `link_format` finding
- **AND** it is still open (no evidence backs it)
