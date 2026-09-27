## ADDED Requirements

### Requirement: Operator work runs in services

An operator verb's work — reading or writing vault files, running git, computing a result
from the vault — SHALL be callable as a service without its router. The router SHALL only
translate arguments and results, publish change events, and audit. A service SHALL return
the wire model when its result has the same fields, rather than a copy of it.

#### Scenario: The baseline is seeded without the admin router

- **GIVEN** a vault with one file whose frontmatter does not parse
- **WHEN** `ValidationService.seed_baseline` runs over it
- **THEN** the baseline file maps that file to `frontmatter_parse`

#### Scenario: Link names are re-synced without the admin router

- **GIVEN** a note linking `[[project/199|Old Name]]` to a project titled "Acme Rollout"
- **WHEN** `link_names.resync_link_names` runs
- **THEN** the note reads `[[project/199|Acme Rollout]]` and the note is reported changed

#### Scenario: Sync answers in the wire model

- **WHEN** `sync.synchronize` runs with sync mode `off`
- **THEN** it returns a `SyncResult` marked disabled
