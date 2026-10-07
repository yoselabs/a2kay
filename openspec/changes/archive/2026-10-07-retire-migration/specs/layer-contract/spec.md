## MODIFIED Requirements

### Requirement: Config-home resolution is substrate

Resolving a2kay's config base directory SHALL live in `a2kay.core`. The vault layout SHALL resolve
its config root without importing any service. Nothing SHALL read or move a config tree from a
former location (`$A2KIT_CONFIG_HOME`, `~/.config/a2kit`).

#### Scenario: The vault layout resolves its derived tree

- **GIVEN** a vault layout being constructed with no explicit config root
- **WHEN** it resolves the default
- **THEN** it reads the config home from `a2kay.core`, and imports no service module

#### Scenario: A former config tree is left alone

- **GIVEN** `~/.config/a2kit/a2kay/default/` exists and the a2kay config home does not hold that instance
- **WHEN** the vault layout resolves
- **THEN** nothing under `~/.config/a2kit` is moved or read
