## MODIFIED Requirements

### Requirement: A key the kind does not declare is refused

`validate_entity` SHALL report `undeclared_field` for every frontmatter key that is neither a
field of the entity's kind (declared or inherited from `base`) nor a server-owned key (`type`,
`id`, `created`, `updated`, `parent`, `attachments`, `projection`, `projection_status`). The finding
is at block severity by default, so a write carrying one is refused, and the doctor reports files
already on disk. The reason SHALL name the key and say to declare it in the kind or leave it out;
it SHALL NOT point at `extra`, which holds what the K migration carried and is not a place for new
data.

#### Scenario: An unknown key is refused on write

- **GIVEN** a kind `project` that declares no field `mood`
- **WHEN** a project is written with `mood: cautious`
- **THEN** the write fails with `undeclared_field` naming `mood`
- **AND** the reason does not mention `extra`

#### Scenario: A key under extra is accepted

- **WHEN** a project is written with `extra: {mood: cautious}`
- **THEN** there is no `undeclared_field` finding

#### Scenario: A server-owned key is not reported

- **GIVEN** a project file on disk carrying `created` and `updated`
- **WHEN** `a2kay doctor` runs
- **THEN** neither key is reported as `undeclared_field`
