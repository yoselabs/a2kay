## ADDED Requirements

### Requirement: A CLI verb runs through the server that owns the vault

A server that owns the vault SHALL serve every verb, CLI-only verbs included, on a CLI endpoint:
MCP over loopback TCP on an ephemeral port, each tool named `<router>_<verb>`, gated by a token
held in a 0600 `cli.token` file in the instance's derived folder and distinct from the agent
token. The server SHALL write the endpoint's URL to `cli.url` in that folder once it is bound
and SHALL remove the file when it stops. A call made through this endpoint SHALL be attributed
to principal `cli` because of the endpoint it arrived through; a client name sent on the agent
endpoint SHALL never yield `cli`.

When another process owns the vault, a CLI verb SHALL be called through that endpoint, reads
and writes alike, and SHALL print the same result and exit with the same code it would running
as the owner. A CLI whose build is newer than the server's SHALL refuse to call it and SHALL
say to restart the server. When the owner holds the lock but has not written `cli.url` yet,
the CLI SHALL wait for it up to a minute, then say the server is starting and to retry.

#### Scenario: A CLI write goes through the server

- **GIVEN** a server owns a vault
- **WHEN** `a2kay entity create --type project --id 8 --title "Zephyr Pilot"` runs from the CLI
- **THEN** it exits zero, the entity is in the vault and committed, and the server's audit log
  holds one `entity.create` line by principal `cli`

#### Scenario: Doctor reads the graph while a server runs

- **GIVEN** a server owns a vault holding project "Acme Rollout"
- **WHEN** `a2kay graph doctor` and `a2kay admin locate --ref project/7` run from the CLI
- **THEN** both succeed against the server's graph

#### Scenario: An agent cannot claim the CLI principal

- **GIVEN** a server owning a vault
- **WHEN** an MCP client named `a2kay-cli` calls `create` on the agent endpoint
- **THEN** the audit line's principal is `mcp:a2kay-cli`, not `cli`

## REMOVED Requirements

### Requirement: A CLI read verb runs while another process owns the vault

**Reason**: the CLI calls the running server for every verb (A CLI verb runs through the server
that owns the vault); reading the owner's last commit beside it saw stale state and could not
write.
**Migration**: none; the same commands work, through the server.
