## ADDED Requirements

### Requirement: Shipped kinds carry optional identity conventions

Every kernel kind SHALL declare two optional identity fields: `aliases` (`list[string]`) and `legal_name` (`string`). `aliases` holds alternate strings that resolve to the entity; `legal_name` holds the single official/canonical name for formal use. Both are optional — a fresh entity with neither validates clean. `title` remains the friendly display name and is the display source of truth; declaring or filling `legal_name` SHALL NOT change `title`.

#### Scenario: Kernel kinds accept aliases and legal_name

- **WHEN** a fresh a2kay instance is initialized
- **THEN** each kernel kind's schema declares optional `aliases` (list[string]) and `legal_name` (string)
- **AND** creating an entity of that kind without either field raises no validation finding

#### Scenario: Filling legal_name leaves title unchanged

- **GIVEN** a company `085` with `title: Fabrikam`
- **WHEN** `legal_name: "Fabrikam Global Industries"` is added
- **THEN** `title` is still `Fabrikam`

### Requirement: Company and Person carry contact enrichment fields

The `k` pack's `company` kind SHALL declare optional `website` (`string`) and `country` (`string`) fields, in addition to the identity conventions. The `person` kind SHALL declare an optional `website` (`string`) field. All are optional and introduce no validation finding when absent.

#### Scenario: Company accepts website and country

- **WHEN** `entity.create(type="company", id="078", slug="contoso", frontmatter={"title": "Contoso", "website": "https://www.contoso.example", "country": "Kazakhstan"})` is called
- **THEN** the entity is written with `website` and `country`
- **AND** no validation finding is raised

#### Scenario: Person accepts website

- **WHEN** a person is created with `website: "https://example.com"`
- **THEN** the entity is written with `website` and raises no validation finding

#### Scenario: Company without enrichment fields validates clean

- **WHEN** a company is created with only `id`, `title`, and `tags`
- **THEN** no validation finding is raised for the absent `website`/`country`/`aliases`/`legal_name`
