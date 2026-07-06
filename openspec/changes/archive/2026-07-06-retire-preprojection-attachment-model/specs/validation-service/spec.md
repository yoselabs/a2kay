## MODIFIED Requirements

### Requirement: Child creation is permitted by parent composition

The system SHALL, when creating a child entity under a parent, verify that the parent's composition permits the child: the child type MUST appear in the parent's composition, and for a card-1 child the parent MUST NOT already contain one. A child type not present in the parent's composition MUST be rejected with reason `child_type_not_permitted`; a second card-1 child MUST be rejected with reason `cardinality_per_parent_exceeded`. Severity follows the existing per-type override model.

#### Scenario: Child type not in parent composition rejected

- **GIVEN** `project` composition permits `adr`, `timeline`, `artifact`, `scoping_doc`
- **WHEN** `entity.create` attempts to create a child type not in that set under a project
- **THEN** the call fails with reason `child_type_not_permitted`

#### Scenario: Second card-1 child rejected

- **GIVEN** a project that already contains its required card-1 `timeline`
- **WHEN** a second `timeline` is created under the same project
- **THEN** the call fails with reason `cardinality_per_parent_exceeded`
