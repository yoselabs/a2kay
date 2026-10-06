## MODIFIED Requirements

### Requirement: A write refused for its fields carries the kind's structure

When a write is refused for its fields — `validation_failed` with any finding whose check is
`undeclared_field`, `required_field`, `type_coerce`, `wrong_type`, `invalid_value`,
`invalid_status`, `link_format`, `link_target` or `link_not_found`, or `link_target_kind` — the
error's `details` SHALL also carry `kind`: the structure `intro(kind=<the written kind>)` returns
(discovery-handshake), so the agent corrects the write without another call. Other refusals SHALL
NOT carry it.

#### Scenario: an undeclared field comes back with the kind

- **WHEN** `create(type="capture", title="Call Robin", fields={"mood": "good"})` is refused because `capture` declares no `mood`
- **THEN** the error is `validation_failed` with an `undeclared_field` finding for `mood`
- **AND** `details.kind` lists `capture`'s fields, as `intro(kind="capture")` would

#### Scenario: a wrong type comes back with the kind

- **WHEN** `update(ref="capture/1", fields={"arrived_at": 12345})` is refused
- **THEN** the error is `validation_failed` with a `wrong_type` finding for `arrived_at`
- **AND** `details.kind` lists `capture`'s fields

#### Scenario: an id collision does not carry the kind

- **WHEN** a create fails `id_exists`
- **THEN** its `details` carry no `kind`
