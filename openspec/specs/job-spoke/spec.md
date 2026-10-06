# job-spoke Specification

## Purpose
First-party, co-resident a2kay jobs reach a2kay's verbs over a2kit 0.44's internal spoke (a 0600 Unix domain socket) without traversing the public MCP/API edge auth. a2kay owns the lease registry behind the spoke's TokenAuth and serializes all writes at the single shared DuckDB store handle.

## Requirements

### Requirement: First-party jobs reach a2kay verbs over an authed local spoke

a2kay SHALL let a first-party, co-resident process (a job spawned by a2kay's own
runner) call a2kay's projected verbs over a2kit's internal spoke — a `0600` Unix
domain socket, off-host-unreachable — without traversing the public MCP/API edge
auth. a2kay SHALL register its lease auth on the spoke by calling
`app.auth(TokenAuth(resolve=...))` in `build_app`, so a spoke call dispatches with
a `Principal` carrying the lease's scopes and receives the **same** dispatcher
treatment (validation, audit, `authorize=`, `if_version`, typed-error mapping) as
a public call. Registering the spoke auth SHALL NOT alter the public MCP/API edge
auth.

#### Scenario: A leased job writes through the spoke as a scoped actor

- **WHEN** a process presents a valid lease token and invokes a write verb (e.g.
  `entity_update`) over the spoke UDS
- **THEN** the call dispatches with the lease's scoped `Principal`, passes
  `authorize=`, is audited with that subject, and persists through the one shared
  store handle

#### Scenario: The spoke is not the public edge

- **WHEN** a caller without a valid lease token connects to the spoke socket
- **THEN** the call is rejected (401) and no public OAuth/API-key path is consulted

#### Scenario: Public edge is unaffected

- **WHEN** the spoke auth is registered and a public MCP/API caller connects over
  the network listener
- **THEN** that caller is still authenticated by the public edge auth, unchanged

### Requirement: a2kay owns a process-local lease registry

a2kay SHALL own an in-process lease registry that mints a lease (a token mapped to
a `Principal` with least-privilege scopes) when a job is spawned and revokes it
when the job exits. The registry SHALL expose `resolve(token) -> Principal | None`
for `TokenAuth` to call per request, so revocation takes effect on the next call
and a lease never expires mid-call. Lease tokens SHALL live only in the running
serve process and SHALL NOT be written into the vault or any synced location.

#### Scenario: Revocation takes effect on the next call

- **GIVEN** a minted lease whose token resolves to a scoped `Principal`
- **WHEN** the lease is revoked and the same token is presented on a later call
- **THEN** `resolve` returns `None` and the call is rejected (401)

#### Scenario: A long-lived lease never expires mid-run

- **GIVEN** a lease held for the duration of a long job
- **WHEN** the job presents the same token across many calls while the lease
  remains in the live set
- **THEN** every call resolves to the same `Principal` (no fixed TTL)

#### Scenario: Tokens are not persisted to the vault

- **WHEN** leases are minted and revoked during a serve session
- **THEN** no lease token is written to the vault or any synced/derived file

### Requirement: Writes are serialized at the single shared store handle

a2kay SHALL serialize all writes through the one set of store handles the owner opened, shared
by the spoke and the public listener (a single write-lock / write-task), so a job-write and an
agent-write cannot interleave and corrupt the store. Each write SHALL be a short, per-file
transaction, and a long-running job SHALL NOT hold the write path across its whole span. The
write serialization SHALL apply to every writer (spoke jobs and public agents alike).

#### Scenario: Concurrent writers do not corrupt the store

- **WHEN** a spoke job-write and a public agent-write target the store at the same
  time
- **THEN** the writes are applied one at a time through the serialized write path
  and the store remains consistent

#### Scenario: A long job releases the writer between units

- **GIVEN** a job that writes many files under one lease
- **WHEN** it persists results
- **THEN** each file is written in its own short transaction and the writer is
  released between files, so public callers are not starved

### Requirement: A job reads edges and search results in sets

The spoke SHALL offer `graph.edges(edge_type, source_type?, limit, cursor)`, returning one page of
edges of that type with source, target and text. An edge with an end the job may not see SHALL
be left out before the page is cut, so a page that carries a cursor is never empty. Entity summaries SHALL carry `derived_from` for an
inline item and SHALL NOT require a `path`. `ctx.search(text, kinds?, mode?, limit)` SHALL search
only the named kinds when `kinds` is given, and SHALL skip embeddings when `mode` is `lex`. A job
SHALL NOT receive a SQL interface or a store handle.

#### Scenario: All evidence edges in one page

- **GIVEN** 300 statements, 40 of them with an `evidence` edge
- **WHEN** a job calls `ctx.graph.edges(edge_type="evidence", limit=500)`
- **THEN** it receives the 40 edges in one call

#### Scenario: Search restricted to statements

- **GIVEN** a statement mentioning "Acme" and a project titled "Acme"
- **WHEN** a job calls `ctx.search("Acme", kinds=["statement"], mode="lex")`
- **THEN** only the statement is returned

#### Scenario: Withheld edges leave no empty page

- **GIVEN** mentions written by and pointing at normal, private and restricted entities
- **WHEN** a job walks `ctx.graph.edges(edge_type="mention", limit=1)` to the end
- **THEN** every page but the last holds one edge, and no page without an edge carries a cursor
