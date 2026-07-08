## MODIFIED Requirements

### Requirement: Describe is schema-derived

The system SHALL provide `ontology.describe(type)` returning a description derived from the registered schema. The description MUST include: `type`, `file_pattern`, `required_relations`, `allowed_relations`, `template_path`, `cardinality_per_instance`, `on_create_emit`, `validation_overrides`. No separate human-authored description field is stored.

The description SHALL additionally include a `constitution` field carrying the ingestion constitution slice relevant to this type: the `global` section body plus the body of every constitution section whose scope heading matches a field name the type declares. When `.a2kay/constitution.md` is absent, or no section matches, `constitution` SHALL be null or empty (never an error). The constitution content is read-only prose sourced from `.a2kay/constitution.md`; `describe` MUST NOT persist or derive constitution state.

#### Scenario: Describe returns schema-derived fields

- **WHEN** `ontology.describe("project")` is called after registration
- **THEN** the response contains exactly the schema fields (no extra free-text description field)

#### Scenario: Describe surfaces the type-scoped constitution slice

- **GIVEN** `.a2kay/constitution.md` has a `## global` section and a `## statements` section
- **AND** the `company` type declares a `statements` field
- **WHEN** `ontology.describe("company")` is called
- **THEN** the `constitution` field contains the `global` section body
- **AND** it contains the `statements` section body

#### Scenario: Describe omits non-matching constitution sections

- **GIVEN** `.a2kay/constitution.md` has a `## statements` section
- **AND** the `note` type does NOT declare a `statements` field
- **WHEN** `ontology.describe("note")` is called
- **THEN** the `constitution` field does NOT contain the `statements` section body
- **AND** it still contains the `global` section body if present

#### Scenario: Absent constitution file yields no constitution content

- **GIVEN** `.a2kay/constitution.md` does not exist
- **WHEN** `ontology.describe("company")` is called
- **THEN** the `constitution` field is null or empty
- **AND** no error is raised
