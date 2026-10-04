## ADDED Requirements

### Requirement: A kind may declare its domain time

A kind MAY declare `time:`, a field name or an ordered list of field names, naming the
`datetime` field(s) that say when an entity of that kind happened. Each name SHALL be a field
the kind declares with type `datetime`; any other SHALL fail the meta-schema with the reason.
`when` SHALL be reserved: a kind SHALL NOT declare a field named `when`, because `when` is
every kind's domain time in a query. The bundled call, capture, decision, journal, signal,
register_item and source kinds SHALL declare `time:`.

#### Scenario: time names a datetime field

- **GIVEN** a kind whose `time:` is `arrived_at` and whose `arrived_at` is a `datetime`
- **WHEN** it is validated
- **THEN** it is accepted

#### Scenario: time naming a non-datetime or undeclared field is refused

- **WHEN** a kind's `time:` names a `string` field, or a field it does not declare
- **THEN** validation fails naming the field

#### Scenario: a field named when is refused

- **WHEN** a kind declares a field named `when`
- **THEN** validation fails saying `when` is reserved and to list the field under `time:`
