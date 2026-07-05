# ontology-engine

## ADDED Requirements

### Requirement: Every kind declares a when_to_use trigger

A `KindSchema` SHALL carry a required `when_to_use` string — a one-line trigger describing when an agent should reach for this kind. The packaged meta-schema SHALL enforce its presence: a kind definition missing (or with an empty) `when_to_use` fails on the register/update path and is surfaced as a finding on the load path, exactly like any other required meta-schema constraint. `when_to_use` has no validation or storage effect on entity instances; its sole consumer is the discovery `intro` verb, which surfaces it as the kind menu.

#### Scenario: A kind without when_to_use is rejected on register

- **WHEN** `ontology.register` is called with a kind definition that omits `when_to_use`
- **THEN** the call fails with a malformed-schema error naming the missing `when_to_use`
- **AND** no config file is written

#### Scenario: when_to_use round-trips through ontology YAML

- **WHEN** a kind declaring `when_to_use` is persisted and reloaded
- **THEN** the reloaded `KindSchema` carries the same `when_to_use` string

## REMOVED Requirements

### Requirement: Fields declare read-side name aliases

**Reason**: Read-side field aliasing was compat for importing the legacy K corpus, a premise A2K explicitly rejects (greenfield, no back-compat). The whole apparatus (`FieldSpec.aliases`, the `field_value`/`field_present`/`label_field` resolver, the meta-schema `aliases` key) is removed.

**Migration**: None — A2K reads and writes the canonical field name (`title`); no vault relies on aliases.

### Requirement: Fields carry form-friendly metadata

**Reason**: `widget_hint` / `description` (FieldSpec) and `display_priority` (KindSchema) were ADR-0022 scaffolding for a deferred entity-edit UI that does not exist; they have no v0.1 validation or storage effect and no live consumer beyond `describe` passthrough. Removed under the "carry only what is read now" rule; re-add when a UI consumer is real. (`FieldSpec.enum` is retained — it has a live validation consumer.)

**Migration**: None — descriptive-only metadata; dropping it changes no entity behavior.
