## ADDED Requirements

### Requirement: Composition references a known kind

The system SHALL, at schema load and via `validate_vault`, verify that every child kind named in a parent's composition resolves to a registered kind. A composition entry naming an unknown kind MUST be reported as a validation finding (block for a newly registered or updated kind; warn-and-baseline for an existing bootstrapped kind).

#### Scenario: Composition referencing an unknown kind is flagged

- **GIVEN** a parent kind whose composition includes a child kind that is not registered
- **WHEN** `graph.validate_vault()` runs
- **THEN** the report includes a finding that names the parent, the unknown child kind, and the relation name

### Requirement: Child creation is permitted by parent composition

The system SHALL, when creating a child entity under a parent, verify that the parent's composition permits the child: the child kind MUST appear in the parent's composition, and for a card-1 child the parent MUST NOT already contain one. A child kind not present in the parent's composition MUST be rejected with reason `child_kind_not_permitted`; a second card-1 child MUST be rejected with reason `cardinality_per_parent_exceeded`. Severity follows the existing per-kind override model.

#### Scenario: Child kind not in parent composition rejected

- **GIVEN** `project` composition permits `adr`, `timeline`, `raw_signal`, `artifact`, `scoping_doc`
- **WHEN** `entity.create` attempts to create a child kind not in that set under a project
- **THEN** the call fails with reason `child_kind_not_permitted`

#### Scenario: Second card-1 child rejected

- **GIVEN** a project that already contains its required card-1 `timeline`
- **WHEN** a second `timeline` is created under the same project
- **THEN** the call fails with reason `cardinality_per_parent_exceeded`

### Requirement: file_pattern and cardinality consistency is validated

The system SHALL surface any `file_pattern`↔cardinality/shape mismatch (per the ontology-engine schema-load check) through the validation service so it appears in `validate_vault` output with the same severity model as other checks: block for newly registered or updated kinds, warn-and-baseline for existing bootstrapped kinds.

#### Scenario: Pattern mismatch appears in validate_vault

- **GIVEN** a bootstrapped kind whose `file_pattern` does not match its composition cardinality
- **WHEN** `graph.validate_vault()` runs
- **THEN** the mismatch is reported as a warning (baselined, non-blocking)
