## MODIFIED Requirements

### Requirement: Child creation is permitted by parent composition

The system SHALL, when creating a child entity under a parent, verify that the parent's composition permits the child: the child type MUST appear in the parent's composition, and for a card-1 child the parent MUST NOT already contain one. A child type not present in the parent's composition MUST be rejected with reason `child_type_not_permitted`; a second card-1 child MUST be rejected with reason `cardinality_per_parent_exceeded`. Severity follows the existing per-type override model.

#### Scenario: Child type not in parent composition rejected

- **GIVEN** `project` composition permits `adr`, `timeline`, `artifact`, `scoping_doc`
- **WHEN** `entity.create` attempts to create a child type not in that set under a project
- **THEN** the call fails with reason `child_type_not_permitted`

#### Scenario: Second card-1 child rejected

- **GIVEN** a project that already contains its `timeline` child (declared `children: {timeline: "1"}`)
- **WHEN** a second `timeline` is created under the same project
- **THEN** the call fails with reason `cardinality_per_parent_exceeded`

### Requirement: A required relation is a child the entity must contain

A kind declares its children in `children:` (child kind → cardinality token); a child is a file
stored inside the parent's folder (ADR 0027). A relation to an entity that is not a child is a
link field. For a `children:` entry whose minimum is at least 1, `validate_vault` SHALL report
`required_relation` for every entity that contains, directly, fewer entities of that kind than
the minimum, reading containment from the index; the reason SHALL name the entity, the child
entry and the child kind. `validate_entity` SHALL NOT check a child entry, since one entity's
frontmatter does not show its children. A required link field SHALL be checked by
`validate_entity` as a frontmatter key. The finding is at warn severity by default.

#### Scenario: A project with its timeline passes

- **GIVEN** `Projects/007-acme/README.md` and `Projects/007-acme/timeline.md`, and no `timeline:` key
- **WHEN** `graph.validate_vault()` runs
- **THEN** no `required_relation` is reported for `project/7`

#### Scenario: A project without its timeline is reported

- **GIVEN** `Projects/007-acme/README.md` and no timeline file inside its folder
- **WHEN** `graph.validate_vault()` runs
- **THEN** a `required_relation` finding names `project/7`, `timeline` and the kind `timeline`

#### Scenario: A write does not check children

- **GIVEN** a project whose frontmatter has no `timeline:` key
- **WHEN** `validate_entity` runs on it
- **THEN** it reports no `required_relation`

#### Scenario: A required link relation is a frontmatter key

- **GIVEN** a kind with a required link field `employer: link[company]`
- **WHEN** `validate_entity` runs on an entity with no `employer:` key
- **THEN** it reports `required_field` `missing:employer`

## ADDED Requirements

### Requirement: A key the kind does not declare is refused

`validate_entity` SHALL report `undeclared_field` for every frontmatter key that is neither a
field of the entity's kind (declared or inherited from `base`) nor a server-owned key (`type`,
`id`, `created`, `updated`, `parent`, `attachments`, `projection`, `projection_status`). The finding
is at block severity by default, so a write carrying one is refused, and the doctor reports files
already on disk. The reason SHALL name the key and say that free-form data goes under `extra`.

#### Scenario: An unknown key is refused on write

- **GIVEN** a kind `project` that declares no field `mood`
- **WHEN** a project is written with `mood: cautious`
- **THEN** the write fails with `undeclared_field` naming `mood` and pointing at `extra`

#### Scenario: A key under extra is accepted

- **WHEN** a project is written with `extra: {mood: cautious}`
- **THEN** there is no `undeclared_field` finding

#### Scenario: A server-owned key is not reported

- **GIVEN** a project file on disk carrying `created` and `updated`
- **WHEN** `a2kay doctor` runs
- **THEN** neither key is reported as `undeclared_field`
