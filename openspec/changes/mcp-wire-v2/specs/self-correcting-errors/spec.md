## MODIFIED Requirements

### Requirement: wrong-input errors carry their valid set

When a verb rejects an input because it names something outside a known set, the raised typed error SHALL carry that valid set in `details` so the agent can correct without a second exploratory round-trip. Specifically: an unknown entity type SHALL carry the sorted list of registered types; an unknown `query` filter field SHALL carry the sorted list of allowed fields; an unknown `attachment` format SHALL carry the list of allowed formats. Each such error SHALL carry its catalogue `code`: `unknown_type` for a type, `invalid_argument` with `details.argument` naming the parameter for the others.

#### Scenario: unknown type lists the registered types

- **WHEN** a verb is called with a `type` that is not registered in the ontology
- **THEN** it fails with `code == "unknown_type"`, `details.type` naming the given type and `details.registered` listing the registered type names

#### Scenario: unknown filter field lists the allowed fields

- **WHEN** `query` is called with a `where` key outside the allowed set
- **THEN** it fails with `code == "invalid_argument"`, `details.argument == "where"` and `details.allowed` listing the permitted fields

#### Scenario: unknown download format lists the allowed formats

- **WHEN** `attachment` is called with a `format` other than `bytes` or `link`
- **THEN** it fails with `code == "invalid_argument"`, `details.argument == "format"` and `details.allowed == ["bytes", "link"]`
