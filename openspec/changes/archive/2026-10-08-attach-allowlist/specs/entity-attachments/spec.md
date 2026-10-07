## ADDED Requirements

### Requirement: A local file is attached only from an allowed folder

`attach.local_file` SHALL be resolved, following `..` and symbolic links, before the file is opened,
and SHALL be read only when the resolved path lies inside the vault, inside a folder listed in
`A2KAY_ATTACH_DIRS` (`os.pathsep`-separated; default `~/Documents/Drop` and `~/Downloads`), or
inside the configured inbox folder. Any other path SHALL be refused `invalid_argument` with reason
`attachment_path_not_allowed` and `details.allowed` listing the allowed folders.

#### Scenario: A file outside the allowed folders is refused
- **GIVEN** `A2KAY_ATTACH_DIRS` names one folder
- **WHEN** a create attaches a file outside it and outside the vault
- **THEN** the create is refused `attachment_path_not_allowed` and nothing is written

#### Scenario: A symlink out of an allowed folder is refused
- **GIVEN** a symlink inside an allowed folder pointing at a file outside
- **WHEN** a create attaches the symlink
- **THEN** the create is refused `attachment_path_not_allowed`
