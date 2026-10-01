## MODIFIED Requirements

### Requirement: Bootstrap seeds the constitution without overwriting a live one

A bootstrap pack MAY ship a `constitution.md` seed. `install_bootstrap` SHALL copy it to
`.a2kay/constitution.md` using the same skip-if-exists rule as other pack payload: an
existing file is skipped (never overwritten) unless `force=True`. Across a pack `extends`
chain, a later pack's seed overrides an earlier one in the copy plan (consistent with
the ontology payload). When no pack in the chain ships a seed, no constitution file
is created (the surfaces treat its absence as null).

#### Scenario: seed installed into a fresh vault

- **GIVEN** a pack ships a `constitution.md` seed
- **AND** the target vault has no `.a2kay/constitution.md`
- **WHEN** `install_bootstrap` runs for that pack
- **THEN** `.a2kay/constitution.md` is created from the seed
- **AND** the copied path is reported in the install result

#### Scenario: existing constitution is preserved

- **GIVEN** the target vault already has a `.a2kay/constitution.md`
- **WHEN** `install_bootstrap` runs without `force`
- **THEN** the existing file is left unchanged
- **AND** the path is reported as skipped
