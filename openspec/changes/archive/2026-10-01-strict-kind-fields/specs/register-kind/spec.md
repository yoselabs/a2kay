## MODIFIED Requirements

### Requirement: register container and register_item leaf types

The system SHALL register two kernel types: `register` (`shape: container`,
`file_pattern="{parent_path}/registers/{slug}/README.md"`) and `register_item`
(`shape: leaf`, `file_pattern="{parent_path}/{n:04}-{slug}.md"`, `supports_statements: true`).
A `register` SHALL declare `register_item` in its `children:` (`register_item: "0..n"`).
Valid parents of a `register` are derived from the parents whose composition includes
`register` (`project`, `research`, `stage`). `register_item` ids are per-register sequential
ordinals (`{n:04}`) that are never reused, reusing the same id-authority path as the
`decision` kind.

#### Scenario: register created under a project

- **GIVEN** project P136 exists at `Projects/136-a2kay/`
- **WHEN** `entity.create(type="register", parent="P136", slug="risks")` is called
- **THEN** the file is created at `Projects/136-a2kay/registers/risks/README.md`

#### Scenario: register_item nested under a register with stable ordinals

- **GIVEN** a `register` exists at `.../registers/risks/`
- **WHEN** `entity.create(type="register_item", parent=<register>, slug="scope-creep")` is called
- **THEN** the file is created at `.../registers/risks/0001-scope-creep.md` with a mutable `status` field
- **AND** a second item is created as `0002-...`, and ordinals are never reused even if `0001` is later deleted
