## ADDED Requirements

### Requirement: A kind may declare a default evidence strength

An ontology kind SHALL be permitted to declare an optional `default_strength`,
one of the tiers `corroborated` or `documented`. It is the strength assigned to an
entity of that kind when the entity does not author its own `strength`. Absence
means the kind supplies no default (its entities are strengthless unless they
author one). The meta-schema SHALL accept the property when present and reject any
value outside the two tiers.

#### Scenario: artifact declares a documented default strength

- **WHEN** a fresh a2kay instance is initialized
- **THEN** the `artifact` kind's schema declares `default_strength` equal to
  `documented`

#### Scenario: A kind without a default omits the property

- **WHEN** a fresh a2kay instance is initialized
- **THEN** a subject kind such as `company` declares no `default_strength` and
  validates clean

#### Scenario: An out-of-tier default is rejected

- **GIVEN** a kind definition declaring `default_strength: authoritative`
- **WHEN** the type definition is validated
- **THEN** validation reports the invalid `default_strength`

### Requirement: Evidence kinds accept an authored strength override

A kind usable as evidence SHALL accept an optional authored `strength`
(`string`) field so an individual entity can override its kind default. The
`artifact` kind SHALL declare this field. It is optional and introduces no
validation finding when absent.

#### Scenario: An artifact overrides its default strength

- **WHEN** an artifact is created with `strength: "corroborated"`
- **THEN** the entity is written with `strength` and raises no validation finding

#### Scenario: An artifact without an authored strength validates clean

- **WHEN** an artifact is created with no `strength` field
- **THEN** no validation finding is raised for the absent `strength`
