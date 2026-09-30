## REMOVED Requirements

### Requirement: Path and frontmatter id mismatch is a finding

**Reason**: ADR 0036 writes the id once. A frontmatter id beside a name that carries one is
itself the defect, agreeing or not.
**Migration**: replaced by "An id written twice is a finding"; the check `id_mismatch` becomes
`id_written_twice`.

## ADDED Requirements

### Requirement: An id written twice is a finding

`validate_vault` SHALL report `id_written_twice` for every entity whose kind's `file_pattern`
carries `{id}` and whose frontmatter also has an `id`, whether or not the two agree. The reason
SHALL name both values and SHALL say when they disagree on the canonical form. The id in the
name is authoritative for identity (per graph-index). The finding is at warn severity by default,
escalatable per type via `validation_overrides`.

#### Scenario: A matching copy is reported

- **GIVEN** `Projects/085-x/README.md` with frontmatter `id: 85`
- **WHEN** `graph.validate_vault()` runs
- **THEN** the report includes `id_written_twice` for `project/85`

#### Scenario: A disagreeing copy says so

- **GIVEN** `Projects/052-x/README.md` with frontmatter `id: 42`
- **WHEN** `graph.validate_vault()` runs
- **THEN** the `id_written_twice` reason names `42` and `52` and says they disagree
- **AND** the entity's identity is `52`

#### Scenario: An id written only in frontmatter is not reported

- **GIVEN** a decision whose pattern has no `{id}` and whose frontmatter has `id: '0151'`
- **WHEN** `graph.validate_vault()` runs
- **THEN** no `id_written_twice` is reported for it

### Requirement: A file whose name fits no pattern of its kind is a finding

`validate_vault` SHALL report `unplaced_file` for every indexable file that declares `type:`
naming a registered kind stored as files, and that is not an entity because its path fits none
of that kind's `file_pattern`. The reason SHALL name the path, the kind and the pattern. The
finding is at warn severity by default. A file that declares no `type:`, or an unregistered one,
is not reported.

#### Scenario: An unpadded folder is reported

- **GIVEN** a kind `company` with pattern `Companies/{id:03}-{slug}/README.md`
- **AND** `Companies/94-vestaboard/README.md` declaring `type: company`
- **WHEN** `graph.validate_vault()` runs
- **THEN** the report includes `unplaced_file` naming that path, `company` and the pattern

#### Scenario: A letter-suffixed id is reported

- **GIVEN** `Projects/146c-Pied Piper Hotels/README.md` declaring `type: project` under `{id:03}`
- **WHEN** `graph.validate_vault()` runs
- **THEN** the report includes `unplaced_file` for it

#### Scenario: A plain note is not reported

- **GIVEN** `backlog.md` with no `type:`
- **WHEN** `graph.validate_vault()` runs
- **THEN** no `unplaced_file` is reported for it
