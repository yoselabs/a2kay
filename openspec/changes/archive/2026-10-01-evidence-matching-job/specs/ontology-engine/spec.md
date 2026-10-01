## REMOVED Requirements

### Requirement: statement is a core inline kind

**Reason**: no engine code names `statement` once matching is a pack job (ADR 0037).
**Migration**: replaced by "statement is a kernel-pack inline kind"; vault pack copies refreshed.

## MODIFIED Requirements

### Requirement: Core kinds are always registered

A kind the engine itself depends on SHALL be a core kind: its definition SHALL ship with
the package and SHALL be registered on every vault, whatever pack was installed. A vault MAY
override a core kind's definition, and the vault's definition SHALL win. `delete_type` SHALL
refuse a core kind with reason `core_kind`. `profile` and `ask` SHALL be the core kinds.

#### Scenario: A vault installed with no pack still has a profile kind

- **GIVEN** a vault initialized with `pack="none"`
- **WHEN** its ontology is loaded
- **THEN** `profile` and `ask` are registered

#### Scenario: A core kind cannot be deleted

- **GIVEN** any vault
- **WHEN** `ontology.delete_type(type="profile")` is called
- **THEN** it fails with reason `core_kind` and `profile` stays registered

#### Scenario: A vault override wins

- **GIVEN** a vault whose ontology defines `profile` at `Identity/me.md`
- **WHEN** the ontology is loaded
- **THEN** the kernel's location is `Identity/me.md`

## ADDED Requirements

### Requirement: statement is a kernel-pack inline kind

The kernel pack SHALL ship `statement` (`storage: inline`, `key: content`) with fields `id`,
`content` (required), `link` (`link[any]`), `evidence` and `rejected_evidence` (`list[link[any]]`),
`citations` (`list[string]`) and `attributed_to` (`link[any]`). `citations` holds where a claim
came from as text; it is not evidence and sets no strength. A vault installed with `pack="none"`
SHALL NOT have it.

#### Scenario: A kernel vault has statement

- **GIVEN** a vault installed with the kernel pack
- **WHEN** the ontology loads
- **THEN** `statement` is an inline kind

#### Scenario: A clean-slate vault does not

- **GIVEN** a vault installed with `pack="none"`
- **WHEN** the ontology loads
- **THEN** there is no `statement` kind
