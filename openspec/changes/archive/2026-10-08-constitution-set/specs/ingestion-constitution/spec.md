## ADDED Requirements

### Requirement: The owner's CLI replaces the constitution

`ontology constitution_set(body)` SHALL be on the CLI surface only, SHALL replace
`.a2kay/constitution.md` with `body` inside the vault write scope, so the change is committed
like any vault write, and SHALL return `changed`, false when `body` equals the stored text, in
which case nothing is written. A vault with no constitution path SHALL refuse it.

#### Scenario: A new rule is written and committed

- **WHEN** `constitution_set(body=<text with a new rule>)` is called from the CLI
- **THEN** `.a2kay/constitution.md` holds that text and the result says `changed: true`

#### Scenario: The same text again changes nothing

- **WHEN** it is called again with the same body
- **THEN** the result says `changed: false`
