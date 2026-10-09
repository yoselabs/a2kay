## MODIFIED Requirements

### Requirement: Only the owner appends to the audit log

Only the process that holds the vault's owner lock SHALL append to the audit log. A CLI verb run
while a server owns the vault is a call to that server (serve-single-owner), so the server
appends its line, by principal `cli`.

#### Scenario: A read beside a server leaves no line

- **GIVEN** a server owns the vault
- **WHEN** `a2kay admin locate --ref project/7` runs from the CLI
- **THEN** it succeeds and `audit.jsonl` holds exactly one line for that call, appended by the
  server, by principal `cli`
