## ADDED Requirements

### Requirement: Subject kinds support statements

The shipped ontology SHALL declare `supports_statements: true` on the four subject kinds an agent accumulates findings about — `company`, `person`, `project`, `research` — so each carries the injected canonical `statements` field. The structural/ephemeral kinds (`note`, `adr`, `timeline`, `artifact`) SHALL NOT opt in. For kinds present in both the kernel and k packs (`person`, `project`, `research`), the flag is declared in both so kernel-only and k vaults behave alike; `company` is k-only.

#### Scenario: A migrated company can carry statements

- **WHEN** a fresh a2kay instance with the k pack is initialized
- **THEN** the `company` kind carries the injected `statements` field
- **AND** creating a company with `statements: [{content: "Fabrikam is a Acme client"}]` validates clean

#### Scenario: Structural kinds do not carry statements

- **WHEN** the shipped ontology is loaded
- **THEN** `note`, `adr`, `timeline`, and `artifact` have no `statements` field
