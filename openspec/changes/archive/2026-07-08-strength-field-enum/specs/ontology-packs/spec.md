## MODIFIED Requirements

### Requirement: Evidence kinds accept an authored strength override

A kind usable as evidence SHALL accept an optional authored `strength` field so an
individual entity can override its kind default. The field SHALL be constrained to
the closed tier set `corroborated` and `documented` (the `asserted` floor is never
authored), so an authored value outside that set raises a validation finding. The
allowed values SHALL be discoverable through the ontology description. The
`artifact` kind SHALL declare this field. It is optional and introduces no
validation finding when absent.

#### Scenario: An artifact overrides its default strength

- **WHEN** an artifact is created with `strength: "corroborated"`
- **THEN** the entity is written with `strength` and raises no validation finding

#### Scenario: An artifact without an authored strength validates clean

- **WHEN** an artifact is created with no `strength` field
- **THEN** no validation finding is raised for the absent `strength`

#### Scenario: An out-of-tier authored strength is rejected

- **WHEN** an artifact is created with `strength: "authoritative"`
- **THEN** validation reports the invalid `strength`

#### Scenario: The allowed strengths are discoverable

- **WHEN** the `artifact` kind is described through the ontology
- **THEN** the `strength` field reports its allowed values `corroborated` and
  `documented`
