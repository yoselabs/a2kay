# ontology-packs Specification

## Purpose
A pack is a named, self-contained bundle of kinds — the unit in which an ontology ships, is installed, and is layered. `init` installs a selected pack, defaulting to `kernel`, and records the installed pack in the vault; a pack layers over its base with whole-file override winning, so a domain pack extends the kernel without forking it. Shipped kinds carry optional identity conventions, contact enrichment on Company and Person, statements support on subject kinds, and default evidence strengths that an evidence kind may override per instance.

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

### Requirement: Shipped kinds carry optional identity conventions

Every kernel kind SHALL declare two optional identity fields: `aliases` (`list[string]`) and `legal_name` (`string`). `aliases` holds alternate strings that resolve to the entity; `legal_name` holds the single official/canonical name for formal use. Both are optional — a fresh entity with neither validates clean. `title` remains the friendly display name and is the display source of truth; declaring or filling `legal_name` SHALL NOT change `title`.

#### Scenario: Kernel kinds accept aliases and legal_name

- **WHEN** a fresh a2kay instance is initialized
- **THEN** each kernel kind's schema declares optional `aliases` (list[string]) and `legal_name` (string)
- **AND** creating an entity of that kind without either field raises no validation finding

#### Scenario: Filling legal_name leaves title unchanged

- **GIVEN** a company `085` with `title: Fabrikam`
- **WHEN** `legal_name: "Fabrikam Global Industries"` is added
- **THEN** `title` is still `Fabrikam`

### Requirement: Company and Person carry contact enrichment fields

The `k` pack's `company` kind SHALL declare optional `website` (`string`) and `country` (`string`) fields, in addition to the identity conventions. The `person` kind SHALL declare an optional `website` (`string`) field. All are optional and introduce no validation finding when absent.

#### Scenario: Company accepts website and country

- **WHEN** `entity.create(type="company", id="078", slug="contoso", frontmatter={"title": "Contoso", "website": "https://www.contoso.example", "country": "Kazakhstan"})` is called
- **THEN** the entity is written with `website` and `country`
- **AND** no validation finding is raised

#### Scenario: Person accepts website

- **WHEN** a person is created with `website: "https://example.com"`
- **THEN** the entity is written with `website` and raises no validation finding

#### Scenario: Company without enrichment fields validates clean

- **WHEN** a company is created with only `id`, `title`, and `tags`
- **THEN** no validation finding is raised for the absent `website`/`country`/`aliases`/`legal_name`

### Requirement: Subject kinds support statements

The shipped ontology SHALL declare `supports_statements: true` on the four subject kinds an agent accumulates findings about — `company`, `person`, `project`, `research` — so each carries the injected canonical `statements` field. The structural/ephemeral kinds (`note`, `adr`, `timeline`, `artifact`) SHALL NOT opt in. For kinds present in both the kernel and k packs (`person`, `project`, `research`), the flag is declared in both so kernel-only and k vaults behave alike; `company` is k-only.

#### Scenario: A migrated company can carry statements

- **WHEN** a fresh a2kay instance with the k pack is initialized
- **THEN** the `company` kind carries the injected `statements` field
- **AND** creating a company with `statements: [{content: "Fabrikam is a Acme client"}]` validates clean

#### Scenario: Structural kinds do not carry statements

- **WHEN** the shipped ontology is loaded
- **THEN** `note`, `adr`, `timeline`, and `artifact` have no `statements` field


### Requirement: A kind may declare a default evidence strength

An ontology kind SHALL be permitted to declare an optional `default_strength`,
one of the tiers `corroborated` or `documented`. It is the strength assigned to an
entity of that kind when the entity does not author its own `strength`. Absence
means the kind supplies no default (its entities are strengthless unless they
author one). The meta-schema SHALL accept the property when present and reject any
value outside the two tiers.

#### Scenario: artifact declares a documented default strength

- **WHEN** a fresh a2kay instance is initialized
- **THEN** the `artifact` kind's schema declares `default_strength` equal to
  `documented`

#### Scenario: A kind without a default omits the property

- **WHEN** a fresh a2kay instance is initialized
- **THEN** a subject kind such as `company` declares no `default_strength` and
  validates clean

#### Scenario: An out-of-tier default is rejected

- **GIVEN** a kind definition declaring `default_strength: authoritative`
- **WHEN** the type definition is validated
- **THEN** validation reports the invalid `default_strength`

### Requirement: Evidence kinds accept an authored strength override

A kind usable as evidence SHALL accept an optional authored `strength` field so an
individual entity can override its kind default. The field SHALL be constrained to
the closed tier set `corroborated` and `documented` (the `asserted` floor is never
authored), so an authored value outside that set raises a validation finding. The
allowed values SHALL be discoverable through the ontology description. The
`artifact` kind SHALL declare this field. It is optional and introduces no
validation finding when absent.

#### Scenario: An artifact overrides its default strength

- **WHEN** an artifact is created with `strength: "corroborated"`
- **THEN** the entity is written with `strength` and raises no validation finding

#### Scenario: An artifact without an authored strength validates clean

- **WHEN** an artifact is created with no `strength` field
- **THEN** no validation finding is raised for the absent `strength`

#### Scenario: An out-of-tier authored strength is rejected

- **WHEN** an artifact is created with `strength: "authoritative"`
- **THEN** validation reports the invalid `strength`

#### Scenario: The allowed strengths are discoverable

- **WHEN** the `artifact` kind is described through the ontology
- **THEN** the `strength` field reports its allowed values `corroborated` and
  `documented`
