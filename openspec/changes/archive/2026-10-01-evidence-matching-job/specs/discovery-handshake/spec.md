## MODIFIED Requirements

### Requirement: intro shows open asks

`meta.intro` SHALL offer an `asks` section: the number of open asks at L0, and at L1 (`detail=True`)
the asks themselves (id, question, about, asked_by), oldest first, capped at
`max_entities_per_section` with shown-versus-total. It SHALL report zero when none are open. The
`inbox` and `verification` sections SHALL NOT exist.

#### Scenario: intro counts open asks

- **GIVEN** three open asks
- **WHEN** `meta.intro` is called without `detail`
- **THEN** the `asks` section reports a total of three and lists none

#### Scenario: intro lists open asks at L1

- **GIVEN** three open asks and one answered ask
- **WHEN** `meta.intro(detail=True)` is called
- **THEN** the `asks` section lists the three open asks
