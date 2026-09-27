## ADDED Requirements

### Requirement: Validation reads the ontology live

The validation service SHALL read kinds from the ontology store it is given on every
check, so a kind registered, changed, reloaded or deleted after the service was built is
validated as it is now. There SHALL be no separate registration step.

#### Scenario: A kind registered later is validated

- **GIVEN** a validation service built over the ontology store
- **WHEN** a kind `note` with a required `title` is registered in the store
- **AND** a `note` without `title` is validated
- **THEN** a `required_field` finding is reported
