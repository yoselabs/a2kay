# ontology-packs Specification

## Purpose
TBD - created by archiving change ontology-kernel-and-packs. Update Purpose after archive.
## Requirements
### Requirement: A pack is a named, self-contained bundle

The system SHALL define an **ontology pack** as a package directory
`bootstrap/packs/<name>/` containing a `pack.yml` manifest (fields: `name`,
`description`, optional `extends: <base-pack>`, ordered `kinds` list), an `ontology/`
directory of one `*.yml` per kind, a `templates/` directory of one `*.md` per kind, and
an optional `jobs/` directory. The manifest's `kinds` list SHALL match the ontology yml
filenames in the pack.

#### Scenario: Kernel pack is well-formed

- **WHEN** the `kernel` pack is loaded
- **THEN** `bootstrap/packs/kernel/pack.yml` lists `kinds` = `[note, person, project, artifact, timeline, research, adr]`
- **AND** each listed kind has a matching `ontology/<kind>.yml` and `templates/<kind>.md`

#### Scenario: K pack declares extension

- **WHEN** the `k` pack manifest is loaded
- **THEN** `bootstrap/packs/k/pack.yml` declares `extends: kernel`
- **AND** its `kinds` list includes `scoping_doc` and `company`

### Requirement: Init installs a selected pack, defaulting to kernel

The system SHALL let a fresh vault select which pack to install at init: `kernel`
(default), `k`, or `none`. Installing a pack SHALL resolve `extends` transitively and
apply base packs before the selected pack. Selecting `none` SHALL install zero kinds.
The prior unconditional full-set install SHALL be removed.

#### Scenario: Default init installs the kernel

- **WHEN** a vault is initialized with no pack selection
- **THEN** `.a2kay/ontology/` contains exactly the `kernel` kinds
- **AND** `scoping_doc` and `company` are absent

#### Scenario: Clean-slate init installs nothing

- **WHEN** a vault is initialized with pack `none`
- **THEN** `.a2kay/ontology/` is empty (zero kind ymls)
- **AND** the vault is still functional — `ontology.register` can add a kind

### Requirement: A pack layers over its base, whole-file override wins

When a pack `extends` a base, the system SHALL apply the base's ontology/template files
first, then the pack's, such that a same-named kind file in the pack **replaces** the
base's file and a new-named file is **added**. The installer's skip-if-exists idempotency
SHALL still protect a pre-existing user file (never clobbered without `force`).

#### Scenario: K research overrides kernel research

- **GIVEN** the `k` pack is installed on a fresh vault (via `extends: kernel`)
- **WHEN** `.a2kay/ontology/research.yml` is read
- **THEN** its `file_pattern` is `Researches/{id}-{slug}/readme.md` and `id` is required (the `k` override, not the softened kernel version)
- **AND** `scoping_doc.yml` and `company.yml` are present (added by `k`)

#### Scenario: Existing user file is not clobbered

- **GIVEN** a vault whose `.a2kay/ontology/project.yml` was hand-edited
- **WHEN** a pack install runs without `force`
- **THEN** the hand-edited `project.yml` is preserved (skipped)

### Requirement: Installed pack is recorded in the vault

The system SHALL write a descriptive marker `.a2kay/pack.yml` recording the installed
pack name(s) and version at init, so re-init is idempotent, `force` refreshes the correct
pack, and later ontology updates know the baseline. The marker SHALL be descriptive only —
the `.a2kay/ontology/` files remain authoritative.

#### Scenario: Marker records the kernel install

- **WHEN** a vault is initialized with the default pack
- **THEN** `.a2kay/pack.yml` records `installed: [kernel]` with a version

