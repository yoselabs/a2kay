## REMOVED Requirements

### Requirement: statement is a core inline kind

**Reason**: no engine code names `statement` once matching is a pack job (ADR 0037).
**Migration**: replaced by "statement is a kernel-pack inline kind"; vault pack copies refreshed.

## ADDED Requirements

### Requirement: statement is a kernel-pack inline kind

The kernel pack SHALL ship `statement` (`storage: inline`, `key: content`) with fields `id`,
`content` (required), `link` (`link[any]`), `evidence` and `rejected_evidence` (`list[link[any]]`),
`citations` (`list[string]`) and `attributed_to` (`link[any]`). A vault installed with `pack="none"`
SHALL NOT have it.

#### Scenario: A kernel vault has statement

- **GIVEN** a vault installed with the kernel pack
- **WHEN** the ontology loads
- **THEN** `statement` is an inline kind

#### Scenario: A clean-slate vault does not

- **GIVEN** a vault installed with `pack="none"`
- **WHEN** the ontology loads
- **THEN** there is no `statement` kind
