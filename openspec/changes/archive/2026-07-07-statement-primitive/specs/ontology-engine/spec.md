## ADDED Requirements

### Requirement: Kinds opt into the canonical statements field

The system SHALL define a single canonical `statements` field — `type: list[object]` with sub-fields `content` (`string`, required), `link` (`string`, optional), `evidence` (`list[string]`, optional) — in code, once. An `EntityType` MAY set `supports_statements: true`; when it does, the canonical `statements` field is injected into the kind's fields at load and register time (so it validates and is `describe`d like any field), UNLESS the kind already declares its own `statements` field (then the declared one wins, no double injection). A kind without the flag is unchanged and has no `statements` field. The injected field is optional, so an entity that sets no `statements` raises no finding.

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

### Requirement: The statements convention round-trips as a flag, not a block

The system SHALL persist `supports_statements: true` to a kind's yml and SHALL NOT re-serialize the injected `statements` field into that yml — the canonical nested shape lives only in code. Reloading the persisted yml re-injects the same field. The meta-schema accepts `supports_statements` as a boolean.

#### Scenario: Dump writes the flag and omits the injected block

- **GIVEN** a loaded kind with `supports_statements: true` (statements field injected)
- **WHEN** the kind is persisted to yml
- **THEN** the yml contains `supports_statements: true`
- **AND** the yml contains no nested `statements` field definition

#### Scenario: Round-trip preserves the effective field

- **GIVEN** a kind persisted with `supports_statements: true`
- **WHEN** it is reloaded
- **THEN** the in-memory kind again has the injected `statements` field with `content` required

#### Scenario: Meta-schema accepts the flag

- **WHEN** a type definition declares `supports_statements: true`
- **THEN** meta-schema validation passes
- **AND** a non-boolean `supports_statements` is rejected
