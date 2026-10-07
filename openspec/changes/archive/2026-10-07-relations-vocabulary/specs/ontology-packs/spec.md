## REMOVED Requirements

### Requirement: Company and Person carry contact enrichment fields

**Reason**: the k `company` no longer declares `tags`, which one of its scenarios relied on.
**Migration**: replaced by "Company and Person carry contact and relationship fields"; a company's kind of relationship moves from `tags` to `relationship`.

## ADDED Requirements

### Requirement: Company and Person carry contact and relationship fields

The `k` pack's `company` kind SHALL declare optional `website` (`string`), `country` (`string`) and `relationship` (one of `client | partner | vendor | prospect`) fields, in addition to the identity conventions, and SHALL NOT declare `tags`. The `person` kind SHALL declare optional `website` (`string`) and `location` (`string`) fields, and keeps `tags`. All are optional and introduce no validation finding when absent.

#### Scenario: Company accepts website and country

- **WHEN** `entity.create(type="company", id="078", slug="contoso", frontmatter={"title": "Contoso", "website": "https://www.contoso.example", "country": "Freedonia"})` is called
- **THEN** the entity is written with `website` and `country`
- **AND** no validation finding is raised

#### Scenario: Person accepts website and location

- **WHEN** a person is created with `website: "https://example.com"` and `location: "Lisbon"`
- **THEN** the entity is written with both and raises no validation finding

#### Scenario: Company without enrichment fields validates clean

- **WHEN** a company is created with only `id` and `title`
- **THEN** no validation finding is raised for the absent `website`/`country`/`relationship`/`aliases`/`legal_name`

#### Scenario: A company's relationship is one of four

- **WHEN** a company is created with `relationship: client`
- **THEN** the write succeeds
- **AND** a company created with `relationship: friend` is refused with reason `invalid_value`
- **AND** a company created with `tags` is refused with reason `undeclared_field`
