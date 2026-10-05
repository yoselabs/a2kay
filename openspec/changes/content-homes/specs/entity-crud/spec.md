## ADDED Requirements

### Requirement: A migration can restore an entity's stamps

The entity store SHALL provide `restamp(ref, created=, updated=)`, which sets the stamps it is
given and changes nothing else in the entity: no field, no body, no other stamp, and no
validation run. It SHALL run inside the caller's write scope, report the entity's path to it
and refresh the derived indexes, as every store write does. It is for migration tooling only:
no verb SHALL call it and no MCP tool or CLI verb SHALL expose it, and `created` SHALL stay
refused as a field on every write verb. Both store adapters SHALL implement it.

#### Scenario: Restamp moves created and keeps everything else

- **GIVEN** an entity with `created = 2026-09-30T10:00:00Z` and a body
- **WHEN** `restamp(ref, created=2026-03-14T00:00:00Z)` runs
- **THEN** the entity's `created` is `2026-03-14T00:00:00Z`
- **AND** its fields, body and `updated` are unchanged

#### Scenario: Restamp can put updated back

- **GIVEN** an entity whose `updated` an update just set to now
- **WHEN** `restamp(ref, updated=<the earlier value>)` runs
- **THEN** `updated` is the earlier value

#### Scenario: No surface offers a restamp

- **WHEN** the MCP tool list and the CLI verbs are listed
- **THEN** none of them restamps
- **AND** `entity.update` naming `created` is refused as `server_owned_key`
