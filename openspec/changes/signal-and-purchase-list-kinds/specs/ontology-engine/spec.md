## MODIFIED Requirements

### Requirement: Kinds opt into the canonical statements field

The system SHALL define a single canonical `statements` field — `type: list[object]` with sub-fields `content` (`string`, required), `link` (`string`, optional), `evidence` (`list[string]`, optional), `attributed_to` (`string`, optional) — in code, once. `attributed_to` is a link to the person/company/call entity that said or produced the claim (attribution), distinct from `evidence` (documents/artifacts that corroborate the claim, feeding the strength/basis ladder). An `EntityType` MAY set `supports_statements: true`; when it does, the canonical `statements` field is injected into the kind's fields at load and register time (so it validates and is `describe`d like any field), UNLESS the kind already declares its own `statements` field (then the declared one wins, no double injection). A kind without the flag is unchanged and has no `statements` field. The injected field is optional, so an entity that sets no `statements` raises no finding; `attributed_to` is likewise optional within each statement entry.

#### Scenario: Opted-in kind gains a validatable statements field

- **GIVEN** a kind `company` with `supports_statements: true`
- **WHEN** its schema is loaded and `describe`d
- **THEN** it has a `statements` field of type `list[object]` whose sub-field `content` is required
- **AND** an entity setting `statements: [{content: "Robin's employer", link: "[[Robin]]"}]` validates clean
- **AND** an entity setting `statements: [{link: "[[x]]"}]` (no `content`) emits a `type_coerce` finding

#### Scenario: Kind without the flag has no statements field

- **GIVEN** a kind `note` without `supports_statements`
- **WHEN** its schema is loaded
- **THEN** it has no `statements` field and an entity without statements validates clean

#### Scenario: A statement records attribution separately from evidence

- **GIVEN** a kind with `supports_statements: true`
- **WHEN** an entity sets `statements: [{content: "FastMCP 3.x ships typed errors", attributed_to: "[[person/12|Alex]]", evidence: ["[[artifact/7|call-transcript]]"]}]`
- **THEN** it validates clean
- **AND** `attributed_to` and `evidence` are both present on the same statement entry without conflict, one denoting who said it and the other what corroborates it
