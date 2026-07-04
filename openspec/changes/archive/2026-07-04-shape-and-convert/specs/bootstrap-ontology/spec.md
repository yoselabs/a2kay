## MODIFIED Requirements

### Requirement: Ten foundational kinds ship with the package

The system SHALL ship 10 foundational entity kinds with the a2kay package, packaged as bootstrap YAML files under `a2kay/bootstrap/ontology/`: `note`, `project`, `research`, `adr`, `scoping_doc`, `timeline`, `raw_signal`, `artifact`, `person`, `profile`. Each kind ships with schema, template, `file_pattern`, and an explicit `shape` (`leaf` or `container`) that agrees with its `file_pattern` so no shape is inferred at runtime and no `schema_shape_mismatch` finding is raised on the shipped ontology.

#### Scenario: All 10 kinds registered after bootstrap

- **WHEN** a fresh a2kay instance is initialized
- **THEN** `ontology.list()` returns exactly these 10 kinds: `note`, `project`, `research`, `adr`, `scoping_doc`, `timeline`, `raw_signal`, `artifact`, `person`, `profile`

#### Scenario: Every shipped kind declares a shape consistent with its pattern

- **WHEN** a fresh a2kay instance is initialized and `validate_vault` runs
- **THEN** every shipped kind has an explicit `shape` declared
- **AND** no `schema_shape_mismatch` finding is reported for any shipped kind
