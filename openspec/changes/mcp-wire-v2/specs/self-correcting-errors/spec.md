## MODIFIED Requirements

### Requirement: wrong-input errors carry their valid set

When a verb rejects an input because it names something outside a known set, the raised typed error SHALL carry that valid set in `details` so the agent can correct without a second exploratory round-trip. Each such error SHALL carry its catalogue `code`. Specifically: an unknown entity type SHALL fail `unknown_type` with the sorted registered types; a `find` filter the ontology rules out SHALL fail `invalid_filter` with one finding per problem, each carrying the valid set (`allowed`) where one exists — for an unknown field, the sorted filterable fields; an unknown `find` order SHALL fail `bad_order` with the sortable names; an unknown `read` section SHALL fail `unknown_section` with valid section ids; an unknown `intro` section, `find` facet or `attachment` format SHALL fail `invalid_argument` with `details.argument` naming the parameter and `details.allowed`.

#### Scenario: unknown type lists the registered types

- **WHEN** a verb is called with a `type` that is not registered in the ontology
- **THEN** it fails with `code == "unknown_type"`, `details.type` naming the given type and `details.registered` listing the registered type names

#### Scenario: unknown filter field lists the allowed fields

- **WHEN** `find` is called with a `where` key outside the allowed set
- **THEN** it fails with `code == "invalid_filter"` and a finding with `check` `undeclared_field` whose `allowed` lists the permitted fields

#### Scenario: an unknown order or section is told by its code

- **WHEN** `find` is called with `order="-priority"`, or `read` with a `section` the body lacks
- **THEN** the first fails with `code == "bad_order"` and `details.allowed` including `when`
- **AND** the second fails with `code == "unknown_section"` and `details.allowed` listing section ids

#### Scenario: unknown download format lists the allowed formats

- **WHEN** `attachment` is called with a `format` other than `bytes` or `link`
- **THEN** it fails with `code == "invalid_argument"`, `details.argument == "format"` and `details.allowed == ["bytes", "link"]`

## ADDED Requirements

### Requirement: A write refused for its fields carries the kind's structure

When a write is refused for its fields — `validation_failed` with any finding whose check is
`undeclared_field`, `required_field`, `type_coerce`, `invalid_value`, `invalid_status`,
`link_format` or `link_target`, or `link_target_kind` — the error's `details` SHALL also carry
`kind`: the structure `intro(kind=<the written kind>)` returns (discovery-handshake), so the
agent corrects the write without another call. Other refusals SHALL NOT carry it.

#### Scenario: an undeclared field comes back with the kind

- **WHEN** `create(type="capture", title="Call Robin", fields={"mood": "good"})` is refused because `capture` declares no `mood`
- **THEN** the error is `validation_failed` with an `undeclared_field` finding for `mood`
- **AND** `details.kind` lists `capture`'s fields, as `intro(kind="capture")` would

#### Scenario: an id collision does not carry the kind

- **WHEN** a create fails `id_exists`
- **THEN** its `details` carry no `kind`
