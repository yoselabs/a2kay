## ADDED Requirements

### Requirement: A refused attachment writes nothing

`create(attach=…)` and `update(attach=…)` SHALL read and check the attachment against every rule
before writing anything. When the attachment is refused, the call SHALL write nothing: no entity is
created, and an update changes no field, body or parent.

#### Scenario: A create with a refused attachment leaves no entity
- **WHEN** a create attaches a file outside the allowed folders
- **THEN** it is refused `attachment_path_not_allowed` and the count of entities of that type is unchanged

#### Scenario: An update with a refused attachment changes nothing
- **WHEN** an update sets a title and attaches a file of a refused type
- **THEN** it is refused and the title is unchanged
