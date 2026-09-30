## MODIFIED Requirements

### Requirement: Documentation states what the code does about git

Module documentation SHALL NOT state that a2kay runs no git commands. Under `serve` the server
commits every vault write, commits out-of-band edits in batches, and pushes to the remote;
documentation SHALL say so, and SHALL name the setting that decides whether it pushes
(`history.remote`, environment `A2KAY_HISTORY_REMOTE`).

#### Scenario: A reader asks whether a2kay touches git

- **GIVEN** the vault layout module's documentation
- **WHEN** it describes the git-ready files it writes
- **THEN** it states that the server commits every write and pushes when `history.remote` is
  `auto`, and names the environment variable that turns pushing off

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

- **GIVEN** a vault repository with one unpushed commit
- **WHEN** the history service's status runs (the operator answer that replaced `sync.synchronize`)
- **THEN** it returns the wire history status model with one unpushed commit, without the admin router
