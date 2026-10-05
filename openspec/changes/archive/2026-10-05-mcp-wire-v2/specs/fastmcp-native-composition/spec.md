## ADDED Requirements

### Requirement: Tool names are derived per surface

A verb SHALL have one name per surface, derived from its router and its leaf in one place:

- MCP (agent-facing): the leaf alone (`read`, `attachment`, `intro`).
- CLI (operator): `a2kay <router> <leaf>` (`a2kay entity read`, `a2kay admin locate`).
- Internal job spoke: `<router>_<leaf>` (`entity_read`, `graph_query`), unchanged, because the
  job SDK addresses verbs across routers and the spoke is not agent-facing.

A verb MAY declare an MCP name different from its leaf; that override SHALL change the MCP name
only, never the CLI or spoke name. Every surface SHALL return the same response model for the
same verb.

#### Scenario: One verb, three names

- **WHEN** the entity router's `read` verb is mounted on every surface
- **THEN** it is `read` on MCP, `a2kay entity read` on the CLI, and `entity_read` on the spoke

#### Scenario: A job and an agent get the same model

- **GIVEN** a bundled job calling `ctx.read` over the spoke and an agent calling `read` over MCP for the same entity
- **WHEN** both results are compared
- **THEN** they carry the same fields with the same values
