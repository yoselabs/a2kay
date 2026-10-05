## MODIFIED Requirements

### Requirement: Derived data and secrets live outside the vault

The system SHALL store derived and machine-local data under `$A2KIT_CONFIG_HOME/a2kay/` (NOT in the vault), namely: `registry.yml` (vault path + instance registry), `graph.sqlite`, `search.sqlite`, the audit log `audit.jsonl` with its rotated `audit.jsonl.1`–`.4`, `runs.sqlite`, the `owner.lock` file, conversion cache, and provider tokens. These artifacts are reproducible from the vault (graph, search), machine-local logs (audit, runs) or machine-local secrets (tokens), and MUST NOT be committed to the vault's git history.

#### Scenario: Derived data is reconstructable

- **GIVEN** an instance whose `$A2KIT_CONFIG_HOME/a2kay/<instance>/graph.sqlite` is deleted
- **WHEN** `admin.reindex` runs against the vault
- **THEN** the graph index is fully rebuilt from the vault files
- **AND** no vault content is lost
