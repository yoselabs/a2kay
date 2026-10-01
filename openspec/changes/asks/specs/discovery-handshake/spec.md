## ADDED Requirements

### Requirement: intro shows open asks

`meta.intro` SHALL offer an `asks` section: the number of open asks at L0, and at L1 (`detail=True`)
the asks themselves (question, about, asked_by), capped at `max_entities_per_section` with
shown-versus-total. It SHALL report zero when none are open.

#### Scenario: intro counts open asks

- **GIVEN** three open asks
- **WHEN** `meta.intro` is called without `detail`
- **THEN** the `asks` section reports a total of three and lists none
