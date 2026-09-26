## ADDED Requirements

### Requirement: Core kinds are always registered

A kind the engine itself depends on SHALL be a core kind: its definition SHALL ship with
the package and SHALL be registered on every vault, whatever pack was installed. A vault MAY
override a core kind's definition, and the vault's definition SHALL win. `delete_type` SHALL
refuse a core kind with reason `core_kind`. `profile` SHALL be a core kind.

#### Scenario: A vault installed with no pack still has a profile kind

- **GIVEN** a vault initialized with `pack="none"`
- **WHEN** its ontology is loaded
- **THEN** `profile` is registered

#### Scenario: A core kind cannot be deleted

- **GIVEN** any vault
- **WHEN** `ontology.delete_type(type="profile")` is called
- **THEN** it fails with reason `core_kind` and `profile` stays registered

#### Scenario: A vault override wins

- **GIVEN** a vault whose ontology defines `profile` at `Identity/me.md`
- **WHEN** the ontology is loaded
- **THEN** the kernel's location is `Identity/me.md`
