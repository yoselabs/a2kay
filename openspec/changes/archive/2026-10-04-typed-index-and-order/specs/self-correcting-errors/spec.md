## MODIFIED Requirements

### Requirement: wrong-input errors carry their valid set

When a verb rejects an input because it names something outside a known set, the raised typed error SHALL carry that valid set in `details` so the agent can correct without a second exploratory round-trip. Specifically: an unknown entity type SHALL carry the sorted list of registered types; a query filter the ontology rules out SHALL be refused with reason `invalid_filter` and one finding per problem, each carrying the valid set (`allowed`) where one exists — for an unknown field, the sorted filterable fields; an unknown download format SHALL carry the list of allowed formats. Each such error SHALL also carry a machine-readable `reason`.

#### Scenario: unknown type lists the registered types

- **WHEN** a verb is called with a `type` that is not registered in the ontology
- **THEN** it raises `UnknownTypeError` with `details.reason == "unknown_type"` and `details.registered` listing the registered type names

#### Scenario: unknown filter field lists the allowed fields

- **WHEN** `graph.query` is called with a `where` key outside the allowed set
- **THEN** it raises with `details.reason == "invalid_filter"` and a finding with `check` `undeclared_field` whose `allowed` lists the permitted fields

#### Scenario: unknown download format lists the allowed formats

- **WHEN** `entity.download` is called with a `format` other than `bytes` or `link`
- **THEN** it raises with `details.reason == "invalid_format"` and `details.allowed == ["bytes", "link"]`
