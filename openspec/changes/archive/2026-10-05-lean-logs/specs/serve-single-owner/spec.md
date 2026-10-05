## MODIFIED Requirements

### Requirement: A CLI read verb runs while another process owns the vault

When another process holds the owner lock, a CLI verb marked read or list SHALL run against the
owner's last committed state instead of refusing: the CLI opens the graph read-only, does not
run the start-up index pass, touches no derived file the owner manages, and appends no audit
line (audit-log: only the owner appends). A CLI verb that is not marked read or list SHALL
refuse with `OwnerConflictError`, as before. `admin sync` keeps asking the running server to sync.

#### Scenario: Doctor reads the graph while a server runs

- **GIVEN** a server owns a vault holding project "Acme Rollout"
- **WHEN** `a2kay graph doctor` and `a2kay admin locate --ref project/7` run from the CLI
- **THEN** both succeed against the server's graph

#### Scenario: A CLI write still refuses

- **GIVEN** a server owns the vault
- **WHEN** `a2kay entity create` runs from the CLI
- **THEN** it exits non-zero with the owner-conflict message and writes nothing
