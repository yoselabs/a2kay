## MODIFIED Requirements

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

The CLI SHALL decide from `cli.url` before it opens anything: when the file names an endpoint
that answers, the verb SHALL be called there without loading the vault's ontology, opening its
stores or importing the server's code, and a call that does little work SHALL return within half a
second on a current machine. A `cli.url` whose endpoint refuses the connection while the owner lock
is free was left by a stopped server: the CLI SHALL run as the owner. The rule SHALL hold inside
the owning process too, so a CLI called from the server's own process goes through its endpoint.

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

#### Scenario: A CLI read beside a server is fast

- **GIVEN** a server owns a vault
- **WHEN** `a2kay admin history_status` runs from the CLI
- **THEN** it prints the server's answer and exits zero within half a second
- **AND** the CLI process never loaded the ontology or opened a store

#### Scenario: A stale endpoint file is passed over

- **GIVEN** a vault whose `cli.url` was left by a server that stopped, and no owner
- **WHEN** a CLI verb runs
- **THEN** it runs as the owner and exits as it would with no file there

#### Scenario: Inside the owning process, the CLI still goes through the endpoint

- **GIVEN** a process that owns a vault and serves its CLI endpoint
- **WHEN** that same process runs a CLI write
- **THEN** the write arrives through the endpoint, attributed to principal `cli`
