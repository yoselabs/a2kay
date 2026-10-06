## ADDED Requirements

### Requirement: A value a write sends fits its field's declared type

Before it writes, a `create` or `update` SHALL check every field value it sends against the
field's declared type. A value that does not fit SHALL produce a `wrong_type` finding, which
SHALL block the write with `validation_failed` and nothing written. Each finding SHALL name the
field (`field`), say why (`reason`) and give the form the field takes (`expected`). The check
covers:

- `datetime`: a string in one of the forms the read side and `find` accept, which are `YYYY`,
  `YYYY-MM`, `YYYY-MM-DD` or an ISO instant (`2026-07-09T10:00:00Z`). A number is not a time.
- `int`: an integer, and `true`/`false` are not integers. `bool`: `true` or `false`.
  `string`: text.
- a list field (`list[…]`) takes a list. A scalar sent for a list field SHALL be refused, not
  wrapped into one item. Reading stays lenient: a file that already holds a scalar in a list
  field still reads as one item.
- the items of a list, and the sub-fields of an `object` or inline-kind item, by the same rules.

A link field's value is judged by the link rules (id-links, `link_format`), not by this check.
An enum value outside its set is the existing `invalid_value`/`invalid_status` finding. A value
of `null` is not checked here. The check SHALL apply only to the values a verb write sends.
`validate_entity` over a whole file (store, doctor, reindex, watcher, sync gate) keeps its
severities, so a file written before this rule still reads, indexes and passes the gate, and
an update of its other fields is not refused for the values it already holds.

#### Scenario: An int for a datetime field is refused

- **GIVEN** `capture` declares `arrived_at: datetime`
- **WHEN** `update(ref="capture/1", fields={"arrived_at": 12345})` is called
- **THEN** the call fails with `validation_failed`
- **AND** `details.findings` holds a `wrong_type` finding with `field == "arrived_at"` whose `expected` names `YYYY, YYYY-MM, YYYY-MM-DD or an ISO instant`
- **AND** the file is unchanged

#### Scenario: Partial dates are accepted

- **WHEN** a capture is written with `arrived_at` set to `"2026"`, `"2026-07"`, `"2026-07-09"` or `"2026-07-09T10:00:00Z"`
- **THEN** no `wrong_type` finding is produced

#### Scenario: A scalar for a list field is refused

- **GIVEN** `capture` declares `about: list[link[any]]`
- **WHEN** `update(ref="capture/1", fields={"about": "not-a-list"})` is called
- **THEN** the call fails with `validation_failed` and a `wrong_type` finding for `about` expecting a list

#### Scenario: Ints, bools and text are held to their type

- **WHEN** a write sends `"5"` for an `int` field, `"yes"` for a `bool` field, or `7` for a `string` field
- **THEN** each is a `wrong_type` finding naming its field and its expected form

#### Scenario: A file's old value does not block an unrelated update

- **GIVEN** a capture file edited by hand to hold `arrived_at: 12345`
- **WHEN** it is updated with only `status: "parked"`
- **THEN** the write succeeds
- **AND** the doctor still reports the old value as a `type_coerce` warning

## MODIFIED Requirements

### Requirement: Type fields compile to a JSON Schema

The system SHALL compile a type's `FieldSpec` list to a JSON Schema object (`{type: object, properties, required}`) using a fixed type mapping: `string`→`{type:string}`, `int`→`{type:integer}`, `bool`→`{type:boolean}`, `datetime`→`{type:string, format:kay-time}`, `list[string]`→`{type:array, items:{type:string}}`. A field with `required=True` is added to the schema's `required` array. A field declaring `enum` compiles that to the JSON Schema `enum` constraint. Validation uses the `jsonschema` library with a shared `FormatChecker`. The `kay-time` format accepts every form the read side reads as a time (`core.time_interval.interval`): `YYYY`, `YYYY-MM`, `YYYY-MM-DD`, or an ISO instant with or without a zone. The real KB stores bare dates (adr `date:`) and month-precision dates, and a stricter mapping would warn on values every reader accepts. The system registers its **own** `kay-time` checker, so the format is actually enforced and never silently absent.

#### Scenario: Required and typed properties compile

- **GIVEN** type `project` declares required `title: string` and optional `created: datetime`
- **WHEN** its field JSON Schema is compiled
- **THEN** the schema has `properties.title.type = "string"`, `required` includes `title` but not `created`
- **AND** `properties.created` accepts `2026`, `2026-04`, a bare ISO date and a full ISO date-time, while rejecting a non-date string

#### Scenario: Enum compiles to a value constraint

- **GIVEN** a field `status` declares `enum: ["active", "parked", "done"]`
- **WHEN** frontmatter sets `status` to a value outside that set
- **THEN** `validate_entity` emits an `invalid_status` finding naming `status`, whose facts carry `allowed`

### Requirement: A blocked write is refused with its findings

When validation of a write returns `block` severity, the write SHALL be refused with
`validation_failed`, whose `details.findings` lists every blocking finding as
`{check, field, reason}` (`field` null when the finding is not about one field), plus the
facts the finding carries: `expected` for `wrong_type`, `allowed` for `invalid_value` and
`invalid_status`, `text` and `candidates` for `link_not_found`. When every blocking finding is
a `link_target` finding, the write SHALL instead be refused with `link_target_kind`, whose
`details` name the `field`, the `ref` written, the kind it resolved to (`actual_kind`) and the
kinds the field accepts (`accepted_kinds`). Nothing is written in either case.

#### Scenario: Two blocking findings come back together

- **GIVEN** `person` declares `birthday: datetime` and `role: string`
- **WHEN** a person is created with `birthday: "banana"` and `role: 7`
- **THEN** the call fails with `validation_failed`
- **AND** `details.findings` holds a `wrong_type` finding for `birthday` and one for `role`

#### Scenario: A wrong enum value lists the allowed values

- **WHEN** a capture is updated with `status: "maybe"`
- **THEN** the call fails with `validation_failed`
- **AND** its `invalid_status` finding carries `allowed == ["new", "parked", "triaged", "absorbed", "dropped"]`
