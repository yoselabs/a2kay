## ADDED Requirements

### Requirement: The domain entity layer names no file

The import contracts SHALL forbid the domain entity (`core.entity`), the entity store
interface, the in-memory entity store, the routers, the job SDK and the bundled jobs from
importing the markdown document value (`core.document`), markdown file I/O
(`core.frontmatter_io`) or the file-pattern engine (`core.file_pattern`). Those belong to
the file storage, which parses a file into an entity and renders an entity into a file.

Modules outside this set that still import them — the file storage itself, the feedback
store and the validation gate over files that are not entities, and the core modules that
compute versions and read kind layouts — are outside this contract; narrowing them further
belongs to a later change.

#### Scenario: A router reaching for the document fails the gate

- **GIVEN** a router module
- **WHEN** it imports `a2kay.core.document`
- **THEN** `lint-imports` reports the contract broken

#### Scenario: The memory store holds no document

- **GIVEN** the in-memory entity store
- **WHEN** it imports `a2kay.core.document` or `a2kay.core.frontmatter_io`
- **THEN** `lint-imports` reports the contract broken

#### Scenario: The contract names only modules that exist

- **WHEN** the contract names a module that does not exist
- **THEN** the layer-contract tests fail naming it
