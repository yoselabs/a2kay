## ADDED Requirements

### Requirement: Graph storage holds graph primitives; features own their queries

The graph store SHALL expose nodes, edges, properties, reference resolution and
containment, and SHALL import no feature module. A feature that keeps SQL over the graph's
tables (evidence verification, schema suggestions) SHALL own that SQL in its own module,
over the shared connection, and SHALL return typed results rather than rows keyed by SQL
aliases. A caller that only reads SHALL depend on a read-only interface to the store.

#### Scenario: A renamed SQL alias fails where the SQL lives

- **GIVEN** the mention-cluster query
- **WHEN** one of its column aliases is renamed
- **THEN** the schema-suggestions module's own tests fail, not the wire
