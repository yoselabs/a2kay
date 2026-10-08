## MODIFIED Requirements

### Requirement: Shipped kinds carry optional identity conventions

Every kernel kind SHALL declare two optional identity fields: `aliases` (`set[string]`) and `legal_name` (`string`). `aliases` holds alternate strings that resolve to the entity; `legal_name` holds the single official/canonical name for formal use. Both are optional — a fresh entity with neither validates clean. `title` remains the friendly display name and is the display source of truth; declaring or filling `legal_name` SHALL NOT change `title`.

#### Scenario: Kernel kinds accept aliases and legal_name

- **WHEN** a fresh a2kay instance is initialized
- **THEN** each kernel kind's schema declares optional `aliases` (set[string]) and `legal_name` (string)
- **AND** creating an entity of that kind without either field raises no validation finding

#### Scenario: Filling legal_name leaves title unchanged

- **GIVEN** a company `085` with `title: Fabrikam`
- **WHEN** `legal_name: "Fabrikam Global Industries"` is added
- **THEN** `title` is still `Fabrikam`
